import logging
from datetime import datetime, timezone
from uuid import uuid4

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException

from app.api.schemas import IncidentCreate
from app.agent.orchestrator import (
    investigate_incident,
    get_repository_root,
)
from app.agent.state_machine import (
    get_incident,
    list_incidents,
    reserve_patch_proposal,
    complete_patch_proposal,
    cancel_patch_proposal_reservation,
    get_patch_proposals,
    get_patch_proposal,
)
from app.tools.patch_generator import generate_patch_proposal


logger = logging.getLogger(__name__)

app = FastAPI(
    title="Rootly AI Production Agent",
    description="AI-powered production incident investigation and debugging platform",
    version="1.0.0",
)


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


@app.get("/")
def home():
    return {
        "application": "Rootly AI Production Agent",
        "status": "online",
        "message": "Detect. Investigate. Resolve. Verify.",
    }


@app.post("/incidents")
def create_new_incident(incident: IncidentCreate):
    return investigate_incident(incident)


@app.get("/incidents")
def get_all_incidents():
    incidents = list_incidents()

    return {
        "total": len(incidents),
        "incidents": incidents,
    }


@app.get("/incidents/{incident_id}")
def get_incident_details(incident_id: str):
    incident = get_incident(incident_id)

    if incident is None:
        raise HTTPException(
            status_code=404,
            detail="Incident not found",
        )

    return incident


@app.post("/incidents/{incident_id}/patch-proposals")
def create_incident_patch_proposal(incident_id: str):
    """Generate and persist a patch proposal for a completed incident."""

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

    # Reserve before calling Gemini or Groq.
    try:
        reserve_patch_proposal(
            incident_id,
            proposal_id,
        )

    except KeyError:
        raise HTTPException(
            status_code=404,
            detail="Incident not found",
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        )

    # Generate the proposal after the reservation is persisted.
    try:
        generated = generate_patch_proposal(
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
        )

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
        )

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
        **generated,
    }

    # Replace the reservation with the completed proposal.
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
        )

    except Exception:
        _cancel_reservation_safely(
            incident_id,
            proposal_id,
        )
        raise

    return proposal_record


@app.get("/incidents/{incident_id}/patch-proposals")
def get_incident_patch_proposals(incident_id: str):
    try:
        proposals = get_patch_proposals(incident_id)

    except KeyError:
        raise HTTPException(
            status_code=404,
            detail="Incident not found",
        )

    return {
        "incident_id": incident_id,
        "total": len(proposals),
        "proposals": proposals,
    }


@app.get(
    "/incidents/{incident_id}/patch-proposals/{proposal_id}"
)
def get_incident_patch_proposal(
    incident_id: str,
    proposal_id: str,
):
    try:
        proposal = get_patch_proposal(
            incident_id,
            proposal_id,
        )

    except KeyError:
        raise HTTPException(
            status_code=404,
            detail="Incident not found",
        )

    if proposal is None:
        raise HTTPException(
            status_code=404,
            detail="Patch proposal not found",
        )

    return proposal