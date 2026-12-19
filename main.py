
import logging
from datetime import datetime, timezone
from uuid import uuid4

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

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
    review_patch_proposal,
    reserve_patch_staging,
    complete_patch_staging,
    fail_patch_staging,
)
from app.tools.patch_generator import generate_patch_proposal
from app.api.patch_staging import router as patch_staging_router
from app.tools.patch_workspace import (
    stage_approved_patch_proposal,
    cleanup_patch_workspace,
)


logger = logging.getLogger(__name__)

app = FastAPI(
    title="Rootly AI Production Agent",
    description="AI-powered production incident investigation and debugging platform",
    version="1.0.0",
)

app.include_router(patch_staging_router)


class PatchApprovalRequest(BaseModel):
    reviewer: str = Field(min_length=1, max_length=120)
    note: str | None = Field(default=None, max_length=2000)


class PatchRejectionRequest(BaseModel):
    reviewer: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=1, max_length=2000)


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


def _review_proposal(
    incident_id,
    proposal_id,
    decision,
    reviewer,
    reason=None,
):
    try:
        return review_patch_proposal(
            incident_id=incident_id,
            proposal_id=proposal_id,
            decision=decision,
            reviewer=reviewer,
            reason=reason,
        )

    except KeyError as exc:
        message = str(exc).strip("'")
        raise HTTPException(
            status_code=404,
            detail=message,
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc


def _fail_staging_safely(incident_id, proposal_id, error):
    try:
        fail_patch_staging(
            incident_id=incident_id,
            proposal_id=proposal_id,
            error=error,
        )
    except Exception:
        logger.exception(
            "Could not persist staging failure for incident %s, proposal %s",
            incident_id,
            proposal_id,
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
        generated = generate_patch_proposal(
            evidence=evidence,
            assessment=assessment_data,
            repository_root=get_repository_root(),
        )

    except ValueError as exc:
        _cancel_reservation_safely(incident_id, proposal_id)
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except (RuntimeError, OSError) as exc:
        _cancel_reservation_safely(incident_id, proposal_id)
        logger.warning(
            "Patch generation unavailable: %s",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="Patch generation is currently unavailable",
        ) from exc

    except Exception:
        _cancel_reservation_safely(incident_id, proposal_id)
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
        _cancel_reservation_safely(incident_id, proposal_id)
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    except Exception:
        _cancel_reservation_safely(incident_id, proposal_id)
        raise

    return proposal_record


@app.get("/incidents/{incident_id}/patch-proposals")
def get_incident_patch_proposals(incident_id: str):
    try:
        proposals = get_patch_proposals(incident_id)

    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail="Incident not found",
        ) from exc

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

    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail="Incident not found",
        ) from exc

    if proposal is None:
        raise HTTPException(
            status_code=404,
            detail="Patch proposal not found",
        )

    return proposal


@app.post(
    "/incidents/{incident_id}/patch-proposals/{proposal_id}/approve"
)
def approve_incident_patch_proposal(
    incident_id: str,
    proposal_id: str,
    request: PatchApprovalRequest,
):
    """Approve a proposal for a future controlled execution stage."""
    return _review_proposal(
        incident_id=incident_id,
        proposal_id=proposal_id,
        decision="approved",
        reviewer=request.reviewer,
        reason=request.note,
    )


@app.post(
    "/incidents/{incident_id}/patch-proposals/{proposal_id}/reject"
)
def reject_incident_patch_proposal(
    incident_id: str,
    proposal_id: str,
    request: PatchRejectionRequest,
):
    """Reject a proposal and preserve the review reason."""
    return _review_proposal(
        incident_id=incident_id,
        proposal_id=proposal_id,
        decision="rejected",
        reviewer=request.reviewer,
        reason=request.reason,
    )


@app.post(
    "/incidents/{incident_id}/patch-proposals/{proposal_id}/stage"
)
def stage_incident_patch_proposal(
    incident_id: str,
    proposal_id: str,
):
    """
    Stage an approved patch in an isolated temporary workspace.

    This endpoint does not modify the original repository and does not
    execute commands or tests.
    """
    try:
        proposal = reserve_patch_staging(
            incident_id,
            proposal_id,
        )

    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc).strip("'"),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    staging_result = None

    try:
        staging_result = stage_approved_patch_proposal(
            proposal=proposal,
            repository_root=get_repository_root(),
        )

        completed_proposal = complete_patch_staging(
            incident_id=incident_id,
            proposal_id=proposal_id,
            staging_result=staging_result,
        )

        return completed_proposal

    except ValueError as exc:
        _fail_staging_safely(
            incident_id,
            proposal_id,
            str(exc),
        )

        if staging_result and staging_result.get("workspace_path"):
            try:
                cleanup_patch_workspace(
                    staging_result["workspace_path"]
                )
            except Exception:
                logger.exception("Could not clean up failed staging workspace")

        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except (RuntimeError, OSError) as exc:
        _fail_staging_safely(
            incident_id,
            proposal_id,
            f"Staging failed: {type(exc).__name__}",
        )

        if staging_result and staging_result.get("workspace_path"):
            try:
                cleanup_patch_workspace(
                    staging_result["workspace_path"]
                )
            except Exception:
                logger.exception("Could not clean up failed staging workspace")

        logger.warning(
            "Patch staging unavailable for incident %s: %s",
            incident_id,
            type(exc).__name__,
        )

        raise HTTPException(
            status_code=503,
            detail="Patch staging is currently unavailable",
        ) from exc

    except Exception as exc:
        _fail_staging_safely(
            incident_id,
            proposal_id,
            f"Unexpected staging failure: {type(exc).__name__}",
        )

        if staging_result and staging_result.get("workspace_path"):
            try:
                cleanup_patch_workspace(
                    staging_result["workspace_path"]
                )
            except Exception:
                logger.exception("Could not clean up failed staging workspace")

        logger.exception(
            "Unexpected patch staging error for incident %s, proposal %s",
            incident_id,
            proposal_id,
        )

        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while staging the patch",
        ) from exc
