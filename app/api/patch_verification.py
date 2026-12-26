
import logging

from fastapi import APIRouter, HTTPException

from app.agent.orchestrator import get_repository_root
from app.agent.state_machine import (
    reserve_patch_verification,
    complete_patch_verification,
    fail_patch_verification,
)
from app.tools.verification_runner import run_patch_verification


logger = logging.getLogger(__name__)

router = APIRouter()

VERIFICATION_TIMEOUT_SECONDS = 300


@router.post(
    "/incidents/{incident_id}/patch-proposals/{proposal_id}/verify"
)
def verify_patch_proposal(incident_id: str, proposal_id: str):
    """
    Verify an approved and staged patch inside an isolated Docker container.
    The original repository is never modified.
    """

    # Step 1: Reserve the proposal for verification.
    try:
        proposal = reserve_patch_verification(
            incident_id,
            proposal_id,
        )

    except KeyError as exc:
        message = str(exc.args[0]) if exc.args else str(exc)

        raise HTTPException(
            status_code=404,
            detail=message,
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        logger.exception("Could not reserve patch verification")

        raise HTTPException(
            status_code=500,
            detail="Could not reserve patch verification.",
        ) from exc

    if not isinstance(proposal, dict):
        raise HTTPException(
            status_code=500,
            detail="Patch verification reservation returned invalid data.",
        )

    # Step 2: Execute verification in Docker.
    try:
        verification_result = run_patch_verification(
            proposal=proposal,
            repository_root=get_repository_root(),
            timeout_seconds=VERIFICATION_TIMEOUT_SECONDS,
        )

        # Step 3: Persist the verification result.
        completed_proposal = complete_patch_verification(
            incident_id,
            proposal_id,
            verification_result,
        )

        return {
            "message": "Patch verification completed.",
            "incident_id": incident_id,
            "proposal_id": proposal_id,
            "verification": verification_result,
            "proposal": completed_proposal,
            "patch_applied": False,
            "original_repository_modified": False,
        }

    except (RuntimeError, OSError) as exc:
        logger.exception(
            "Docker patch verification infrastructure failure"
        )

        try:
            fail_patch_verification(
                incident_id,
                proposal_id,
                str(exc),
            )
        except Exception:
            logger.exception(
                "Could not persist patch verification failure"
            )

        raise HTTPException(
            status_code=503,
            detail="Patch verification infrastructure is unavailable.",
        ) from exc

    except Exception as exc:
        logger.exception("Unexpected patch verification failure")

        try:
            fail_patch_verification(
                incident_id,
                proposal_id,
                str(exc),
            )
        except Exception:
            logger.exception(
                "Could not persist unexpected verification failure"
            )

        raise HTTPException(
            status_code=500,
            detail="Patch verification could not be completed.",
        ) from exc


