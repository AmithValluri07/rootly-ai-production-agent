from copy import deepcopy

from fastapi import APIRouter, HTTPException

from app.agent.state_machine import (
    get_incident,
    get_patch_proposal,
)


router = APIRouter(tags=["Recovery Reports"])


def _get_recovery_status(proposal: dict) -> str:
    safety = proposal.get("safety") or {}

    if safety.get("patch_applied") is True:
        return "applied"

    if proposal.get("verification_status") == "passed":
        return "verified_pending_application"

    if proposal.get("verification_status") == "timed_out":
        return "verification_timed_out"

    if proposal.get("verification_status") == "failed":
        return "verification_failed"

    if proposal.get("staging_status") == "staged":
        return "staged_pending_verification"

    if proposal.get("staging_status") == "staging_failed":
        return "staging_failed"

    if proposal.get("review_status") == "rejected":
        return "rejected"

    if proposal.get("review_status") == "approved":
        return "approved_pending_staging"

    return "awaiting_human_review"


@router.get(
    "/incidents/{incident_id}/patch-proposals/{proposal_id}/report"
)
def get_recovery_report(
    incident_id: str,
    proposal_id: str,
):
    """
    Return a read-only recovery report for an incident and patch proposal.

    This endpoint does not modify incident state, approve proposals,
    stage patches, execute tests, or apply patches.
    """

    incident = get_incident(incident_id)

    if incident is None:
        raise HTTPException(
            status_code=404,
            detail="Incident not found",
        )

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

    # Work with copies so the report cannot mutate stored records.
    incident_data = deepcopy(incident)
    proposal_data = deepcopy(proposal)

    safety = proposal_data.get("safety")

    if not isinstance(safety, dict):
        safety = {}

    staging_safety = proposal_data.get("staging_safety")

    if not isinstance(staging_safety, dict):
        staging_safety = {}

    verification = proposal_data.get("verification_result")

    if not isinstance(verification, dict):
        verification = None

    review_history = proposal_data.get("review_history")
    if not isinstance(review_history, list):
        review_history = []

    staging_history = proposal_data.get("staging_history")
    if not isinstance(staging_history, list):
        staging_history = []

    verification_history = proposal_data.get("verification_history")
    if not isinstance(verification_history, list):
        verification_history = []

    if proposal_data.get("review_status") == "pending":
        next_action = "Human review is required."

    elif proposal_data.get("verification_status") == "passed":
        next_action = (
            "Patch is verified. Manual application remains a separate operation."
        )

    elif proposal_data.get("review_status") == "rejected":
        next_action = "The proposal was rejected. No patch was applied."

    else:
        next_action = (
            "Review the recovery lifecycle and verification result."
        )

    return {
        "report_version": "1.0",
        "report_type": "incident_recovery_report",
        "incident_id": incident_id,
        "proposal_id": proposal_id,
        "recovery_status": _get_recovery_status(proposal_data),
        "incident": incident_data,
        "patch_proposal": proposal_data,
        "lifecycle": {
            "incident_status": incident_data.get("status"),
            "review_status": proposal_data.get("review_status"),
            "review_history": deepcopy(review_history),
            "staging_status": proposal_data.get("staging_status"),
            "staging_history": deepcopy(staging_history),
            "verification_status": proposal_data.get(
                "verification_status"
            ),
            "verification_result": deepcopy(verification),
            "verification_history": deepcopy(verification_history),
        },
        "safety": {
            "human_approval_required": safety.get(
                "human_approval_required",
                True,
            ),
            "patch_applied": safety.get(
                "patch_applied",
                False,
            ),
            "original_repository_modified": safety.get(
                "original_repository_modified",
                staging_safety.get(
                    "original_repository_modified",
                    False,
                ),
            ),
            "verification_executed_in_docker": safety.get(
                "verification_executed_in_docker",
                False,
            ),
        },
        "next_action": next_action,
    }
