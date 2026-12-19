import logging

from fastapi import APIRouter, HTTPException

from app.agent.orchestrator import get_repository_root
from app.agent.state_machine import (
    reserve_patch_staging,
    complete_patch_staging,
    fail_patch_staging,
)
from app.tools.patch_workspace import (
    stage_approved_patch_proposal,
    cleanup_patch_workspace,
)

logger = logging.getLogger(__name__)

router = APIRouter()


def _record_staging_failure(incident_id: str, proposal_id: str, message: str):
    try:
        fail_patch_staging(
            incident_id,
            proposal_id,
            message,
        )
    except Exception:
        logger.exception(
            "Could not persist patch staging failure for incident %s",
            incident_id,
        )


def _cleanup_workspace_safely(workspace_path):
    if not workspace_path:
        return

    try:
        cleanup_patch_workspace(workspace_path)
    except FileNotFoundError:
        pass
    except Exception:
        logger.exception("Could not clean up an uncommitted patch workspace")


@router.post(
    "/incidents/{incident_id}/patch-proposals/{proposal_id}/stage"
)
def stage_incident_patch_proposal(
    incident_id: str,
    proposal_id: str,
):
    """
    Stage an approved proposal in an isolated temporary workspace.

    This endpoint does not execute commands or tests and never modifies
    the original repository.
    """
    try:
        proposal = reserve_patch_staging(
            incident_id,
            proposal_id,
        )
    except KeyError as exc:
        message = str(exc).strip("'")
        status_code = 404 if "not found" in message.lower() else 404
        raise HTTPException(
            status_code=status_code,
            detail=message,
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

        completed = complete_patch_staging(
            incident_id,
            proposal_id,
            staging_result,
        )
        return completed

    except ValueError as exc:
        _cleanup_workspace_safely(
            staging_result.get("workspace_path")
            if isinstance(staging_result, dict)
            else None
        )
        _record_staging_failure(
            incident_id,
            proposal_id,
            str(exc),
        )
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except (RuntimeError, OSError) as exc:
        _cleanup_workspace_safely(
            staging_result.get("workspace_path")
            if isinstance(staging_result, dict)
            else None
        )
        logger.warning(
            "Patch staging unavailable for incident %s: %s",
            incident_id,
            type(exc).__name__,
        )
        _record_staging_failure(
            incident_id,
            proposal_id,
            "Patch staging could not be completed",
        )
        raise HTTPException(
            status_code=503,
            detail="Patch staging is currently unavailable",
        ) from exc

    except Exception as exc:
        _cleanup_workspace_safely(
            staging_result.get("workspace_path")
            if isinstance(staging_result, dict)
            else None
        )
        logger.exception(
            "Unexpected patch staging failure for incident %s",
            incident_id,
        )
        _record_staging_failure(
            incident_id,
            proposal_id,
            "Unexpected patch staging failure",
        )
        raise HTTPException(
            status_code=500,
            detail="Patch staging failed unexpectedly",
        ) from exc
