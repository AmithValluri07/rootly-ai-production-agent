
"""Shared service for generating and persisting incident patch proposals."""

import logging
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException

from app.agent.orchestrator import get_repository_root
from app.agent.state_machine import (
    get_incident,
    reserve_patch_proposal,
    complete_patch_proposal,
    cancel_patch_proposal_reservation,
)
from app.tools.patch_generator import generate_patch_proposal


logger = logging.getLogger(__name__)


def _cancel_reservation_safely(incident_id, proposal_id):
    try:
        cancel_patch_proposal_reservation(
            incident_id,
            proposal_id,
        )
    except Exception:
        logger.exception(
            "Could not release patch proposal reservation for incident %s",
            incident_id,
        )


def create_patch_proposal_for_incident(
    incident_id: str,
    generator=None,
):
    """
    Generate and persist a pending patch proposal.

    An optional generator allows API tests and callers to inject
    a controlled patch generator without changing the lifecycle.
    """

    incident = get_incident(incident_id)

    if incident is None:
        raise HTTPException(
            status_code=404,
            detail="Incident not found",
        )

    if incident.get("status") != "completed":
        raise HTTPException(
            status_code=409,
            detail="Patch proposals require a completed investigation",
        )

    investigation = incident.get("investigation")

    if not isinstance(investigation, dict):
        raise HTTPException(
            status_code=409,
            detail="Incident investigation data is unavailable",
        )

    evidence = investigation.get("evidence")
    assessment = investigation.get("assessment")

    if not isinstance(evidence, dict):
        raise HTTPException(
            status_code=409,
            detail="Incident evidence is unavailable",
        )

    if isinstance(assessment, dict):
        assessment_data = assessment

    elif hasattr(assessment, "model_dump"):
        assessment_data = assessment.model_dump()

    else:
        raise HTTPException(
            status_code=409,
            detail="Root cause assessment is unavailable",
        )

    proposal_id = str(uuid4())

    try:
        reserve_patch_proposal(
            incident_id,
            proposal_id,
        )

    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail="Incident not found",
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    try:
        patch_generator = generator or generate_patch_proposal

        generated = patch_generator(
            evidence=evidence,
            assessment=assessment_data,
            repository_root=get_repository_root(),
        )

    except ValueError as exc:
        _cancel_reservation_safely(
            incident_id,
            proposal_id,
        )

        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except (RuntimeError, OSError) as exc:
        _cancel_reservation_safely(
            incident_id,
            proposal_id,
        )

        logger.warning(
            "Patch generation unavailable: %s",
            type(exc).__name__,
        )

        raise HTTPException(
            status_code=503,
            detail="Patch generation is currently unavailable",
        ) from exc

    except Exception:
        _cancel_reservation_safely(
            incident_id,
            proposal_id,
        )
        raise

    proposal_record = {
        "proposal_id": proposal_id,
        "incident_id": incident_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "review_status": "pending",
        "review_history": [],
        **generated,
    }

    try:
        complete_patch_proposal(
            incident_id,
            proposal_id,
            proposal_record,
        )

    except (KeyError, ValueError) as exc:
        _cancel_reservation_safely(
            incident_id,
            proposal_id,
        )

        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    except Exception:
        _cancel_reservation_safely(
            incident_id,
            proposal_id,
        )
        raise

    return proposal_record

