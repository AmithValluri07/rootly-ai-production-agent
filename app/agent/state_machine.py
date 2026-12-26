
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


DATA_DIR = Path("data")
STORE_PATH = DATA_DIR / "incidents.json"

_lock = threading.RLock()

ALLOWED_TRANSITIONS = {
    "received": {"analyzing", "failed"},
    "analyzing": {"completed", "failed"},
    "completed": set(),
    "failed": set(),
}

ACTIVE_PROPOSAL_STATUSES = {
    "generating",
    "pending",
}

REVIEW_DECISIONS = {"approved", "rejected"}

ACTIVE_STAGING_STATUSES = {"staging"}

ACTIVE_VERIFICATION_STATUSES = {"verifying"}

FINAL_VERIFICATION_STATUSES = {
    "passed",
    "failed",
    "timed_out",
}


def _timestamp():
    return datetime.now(timezone.utc).isoformat()


def _load_store():
    if not STORE_PATH.exists():
        return {"incidents": {}}

    try:
        store = json.loads(STORE_PATH.read_text(encoding="utf-8"))

        if (
            not isinstance(store, dict)
            or not isinstance(store.get("incidents"), dict)
        ):
            raise ValueError("Invalid incident store structure")

        return store

    except (json.JSONDecodeError, OSError, ValueError):
        raise RuntimeError(
            "Incident store is unreadable. "
            "Preserve the file and investigate before continuing."
        )


def _save_store(store):
    """Atomically replace the JSON store after flushing data to disk."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    temporary_path = STORE_PATH.with_name(
        f"{STORE_PATH.stem}.{uuid4().hex}.tmp"
    )

    try:
        with temporary_path.open(
            "w",
            encoding="utf-8",
            newline="\n",
        ) as temporary_file:
            json.dump(
                store,
                temporary_file,
                indent=2,
                ensure_ascii=False,
            )

            temporary_file.flush()
            os.fsync(temporary_file.fileno())

        os.replace(temporary_path, STORE_PATH)

    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def create_incident(incident_id, title, severity):
    with _lock:
        store = _load_store()

        if incident_id in store["incidents"]:
            raise ValueError("Incident already exists")

        now = _timestamp()

        record = {
            "incident_id": incident_id,
            "title": title,
            "severity": severity,
            "status": "received",
            "created_at": now,
            "updated_at": now,
            "history": [
                {
                    "state": "received",
                    "timestamp": now,
                }
            ],
            "investigation": None,
            "failure_reason": None,
            "patch_proposals": [],
        }

        store["incidents"][incident_id] = record
        _save_store(store)

        return record


def transition_incident(incident_id, new_state, details=None):
    with _lock:
        store = _load_store()
        record = store["incidents"].get(incident_id)

        if record is None:
            raise KeyError("Incident not found")

        current_state = record["status"]

        if new_state not in ALLOWED_TRANSITIONS[current_state]:
            raise ValueError(
                f"Invalid transition: {current_state} -> {new_state}"
            )

        now = _timestamp()

        record["status"] = new_state
        record["updated_at"] = now

        event = {
            "state": new_state,
            "timestamp": now,
        }

        if details is not None:
            event["details"] = details

        record["history"].append(event)

        if new_state == "completed" and details:
            record["investigation"] = details

        if new_state == "failed" and details:
            record["failure_reason"] = details.get("reason")

        _save_store(store)

        return record


def get_incident(incident_id):
    with _lock:
        store = _load_store()
        return store["incidents"].get(incident_id)


def list_incidents():
    with _lock:
        store = _load_store()
        incidents = list(store["incidents"].values())

        return sorted(
            incidents,
            key=lambda item: item["created_at"],
            reverse=True,
        )


def _get_proposals(record):
    proposals = record.setdefault("patch_proposals", [])

    if not isinstance(proposals, list):
        raise RuntimeError(
            "Incident patch proposal history is invalid"
        )

    return proposals


def _find_proposal(proposals, proposal_id):
    return next(
        (
            item
            for item in proposals
            if isinstance(item, dict)
            and item.get("proposal_id") == proposal_id
        ),
        None,
    )


def _has_active_proposal(proposals):
    return any(
        isinstance(item, dict)
        and item.get("review_status") in ACTIVE_PROPOSAL_STATUSES
        for item in proposals
    )


def reserve_patch_proposal(incident_id, proposal_id):
    """Reserve an incident before contacting an LLM provider."""
    with _lock:
        store = _load_store()
        record = store["incidents"].get(incident_id)

        if record is None:
            raise KeyError("Incident not found")

        if record["status"] != "completed":
            raise ValueError(
                "Patch proposals require a completed investigation"
            )

        proposals = _get_proposals(record)

        if _has_active_proposal(proposals):
            raise ValueError(
                "This incident already has a generating or pending "
                "patch proposal"
            )

        if _find_proposal(proposals, proposal_id) is not None:
            raise ValueError("Patch proposal already exists")

        reservation = {
            "proposal_id": proposal_id,
            "incident_id": incident_id,
            "created_at": _timestamp(),
            "review_status": "generating",
            "status": "generation_in_progress",
        }

        proposals.append(reservation)
        record["updated_at"] = _timestamp()

        _save_store(store)

        return reservation


def complete_patch_proposal(incident_id, proposal_id, proposal):
    """Replace a generation reservation with the completed proposal."""
    with _lock:
        store = _load_store()
        record = store["incidents"].get(incident_id)

        if record is None:
            raise KeyError("Incident not found")

        proposals = _get_proposals(record)

        for index, existing in enumerate(proposals):
            if (
                isinstance(existing, dict)
                and existing.get("proposal_id") == proposal_id
            ):
                if existing.get("review_status") != "generating":
                    raise ValueError(
                        "Proposal is not in the generating state"
                    )

                if proposal.get("proposal_id") != proposal_id:
                    raise ValueError("Proposal ID mismatch")

                if proposal.get("incident_id") != incident_id:
                    raise ValueError("Incident ID mismatch")

                if proposal.get("review_status") != "pending":
                    raise ValueError(
                        "Completed proposal must have pending review status"
                    )

                proposal.setdefault("review_history", [])
                proposals[index] = proposal
                record["updated_at"] = _timestamp()

                _save_store(store)

                return proposal

        raise ValueError("Patch proposal reservation not found")


def cancel_patch_proposal_reservation(incident_id, proposal_id):
    """Remove a reservation when generation fails."""
    with _lock:
        store = _load_store()
        record = store["incidents"].get(incident_id)

        if record is None:
            raise KeyError("Incident not found")

        proposals = _get_proposals(record)

        updated_proposals = [
            item
            for item in proposals
            if not (
                isinstance(item, dict)
                and item.get("proposal_id") == proposal_id
                and item.get("review_status") == "generating"
            )
        ]

        if len(updated_proposals) != len(proposals):
            record["patch_proposals"] = updated_proposals
            record["updated_at"] = _timestamp()
            _save_store(store)


def create_patch_proposal(incident_id, proposal):
    """Persist a completed proposal without using a reservation."""
    with _lock:
        store = _load_store()
        record = store["incidents"].get(incident_id)

        if record is None:
            raise KeyError("Incident not found")

        if record["status"] != "completed":
            raise ValueError(
                "Patch proposals require a completed investigation"
            )

        proposals = _get_proposals(record)

        if _has_active_proposal(proposals):
            raise ValueError(
                "This incident already has a generating or pending "
                "patch proposal"
            )

        proposal_id = proposal.get("proposal_id")

        if not proposal_id:
            raise ValueError("Proposal ID is required")

        if _find_proposal(proposals, proposal_id) is not None:
            raise ValueError("Patch proposal already exists")

        proposal.setdefault("review_history", [])
        proposals.append(proposal)
        record["updated_at"] = _timestamp()

        _save_store(store)

        return proposal


def get_patch_proposals(incident_id):
    with _lock:
        store = _load_store()
        record = store["incidents"].get(incident_id)

        if record is None:
            raise KeyError("Incident not found")

        return _get_proposals(record)


def get_patch_proposal(incident_id, proposal_id):
    with _lock:
        store = _load_store()
        record = store["incidents"].get(incident_id)

        if record is None:
            raise KeyError("Incident not found")

        return _find_proposal(
            _get_proposals(record),
            proposal_id,
        )


def review_patch_proposal(
    incident_id,
    proposal_id,
    decision,
    reviewer,
    reason=None,
):
    """
    Record a human review decision.

    Approval only changes the review status. It never applies a patch.
    """
    if decision not in REVIEW_DECISIONS:
        raise ValueError("Decision must be approved or rejected")

    if not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError("Reviewer identity is required")

    reviewer = reviewer.strip()

    if len(reviewer) > 120:
        raise ValueError("Reviewer identity cannot exceed 120 characters")

    if decision == "rejected":
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("A rejection reason is required")

        reason = reason.strip()

        if len(reason) > 2000:
            raise ValueError("Rejection reason cannot exceed 2000 characters")

    elif reason is not None:
        if not isinstance(reason, str):
            raise ValueError("Review note must be a string")

        reason = reason.strip() or None

        if reason and len(reason) > 2000:
            raise ValueError("Review note cannot exceed 2000 characters")

    with _lock:
        store = _load_store()
        record = store["incidents"].get(incident_id)

        if record is None:
            raise KeyError("Incident not found")

        proposals = _get_proposals(record)
        proposal = _find_proposal(proposals, proposal_id)

        if proposal is None:
            raise KeyError("Patch proposal not found")

        if proposal.get("review_status") != "pending":
            raise ValueError(
                "Only pending proposals can be reviewed; "
                f"current status is '{proposal.get('review_status')}'"
            )

        now = _timestamp()

        review_event = {
            "decision": decision,
            "reviewer": reviewer,
            "timestamp": now,
        }

        if reason is not None:
            review_event["reason"] = reason

        review_history = proposal.setdefault("review_history", [])

        if not isinstance(review_history, list):
            raise RuntimeError("Proposal review history is invalid")

        review_history.append(review_event)

        proposal["review_status"] = decision
        proposal["reviewed_at"] = now
        proposal["reviewed_by"] = reviewer

        if decision == "rejected":
            proposal["rejection_reason"] = reason
        elif reason is not None:
            proposal["review_note"] = reason

        # Explicitly preserve the separation between review and execution.
        safety = proposal.setdefault("safety", {})

        if not isinstance(safety, dict):
            raise RuntimeError("Proposal safety metadata is invalid")

        safety["patch_applied"] = False
        safety["human_approval_required"] = True

        record["updated_at"] = now

        _save_store(store)

        return proposal


def reserve_patch_staging(incident_id, proposal_id):
    """
    Atomically reserve an approved proposal for workspace staging.

    Failed attempts may be retried. Already staged proposals cannot
    be staged again through this lifecycle.
    """
    with _lock:
        store = _load_store()
        record = store["incidents"].get(incident_id)

        if record is None:
            raise KeyError("Incident not found")

        proposal = _find_proposal(
            _get_proposals(record),
            proposal_id,
        )

        if proposal is None:
            raise KeyError("Patch proposal not found")

        if proposal.get("review_status") != "approved":
            raise ValueError(
                "Only approved patch proposals can be staged"
            )

        current_status = proposal.get(
            "staging_status",
            "not_staged",
        )

        if current_status in ACTIVE_STAGING_STATUSES:
            raise ValueError(
                "Patch proposal staging is already in progress"
            )

        if current_status == "staged":
            raise ValueError(
                "Patch proposal has already been staged"
            )

        now = _timestamp()
        history = proposal.setdefault("staging_history", [])

        if not isinstance(history, list):
            raise RuntimeError("Proposal staging history is invalid")

        proposal["staging_status"] = "staging"
        proposal["staging_started_at"] = now
        proposal.pop("staging_failure", None)

        history.append({
            "status": "staging",
            "timestamp": now,
        })

        record["updated_at"] = now
        _save_store(store)

        return proposal


def complete_patch_staging(
    incident_id,
    proposal_id,
    staging_result,
):
    """Persist the result of a successful isolated workspace staging."""
    if not isinstance(staging_result, dict):
        raise ValueError("Staging result must be a dictionary")

    workspace_path = staging_result.get("workspace_path")
    staged_files = staging_result.get("staged_files")

    if not isinstance(workspace_path, str) or not workspace_path:
        raise ValueError("Staging result has no workspace path")

    if not isinstance(staged_files, list) or not staged_files:
        raise ValueError("Staging result has no staged files")

    with _lock:
        store = _load_store()
        record = store["incidents"].get(incident_id)

        if record is None:
            raise KeyError("Incident not found")

        proposal = _find_proposal(
            _get_proposals(record),
            proposal_id,
        )

        if proposal is None:
            raise KeyError("Patch proposal not found")

        if proposal.get("staging_status") != "staging":
            raise ValueError(
                "Proposal does not have an active staging reservation"
            )

        now = _timestamp()
        history = proposal.setdefault("staging_history", [])

        if not isinstance(history, list):
            raise RuntimeError("Proposal staging history is invalid")

        proposal["staging_status"] = "staged"
        proposal["staged_at"] = now
        proposal["workspace_path"] = workspace_path
        proposal["staged_files"] = staged_files
        proposal["staging_safety"] = staging_result.get(
            "safety",
            {},
        )

        history.append({
            "status": "staged",
            "timestamp": now,
            "staged_files": staged_files,
        })

        # Staging never means applying the patch to the source repository.
        safety = proposal.setdefault("safety", {})

        if not isinstance(safety, dict):
            raise RuntimeError("Proposal safety metadata is invalid")

        safety["patch_applied"] = False
        safety["original_repository_modified"] = False
        safety["commands_executed"] = False
        safety["tests_executed"] = False

        record["updated_at"] = now
        _save_store(store)

        return proposal


def fail_patch_staging(
    incident_id,
    proposal_id,
    error,
):
    """Persist a failed staging attempt and allow a later retry."""
    if not isinstance(error, str) or not error.strip():
        error = "Patch staging failed"

    error = error.strip()[:1000]

    with _lock:
        store = _load_store()
        record = store["incidents"].get(incident_id)

        if record is None:
            raise KeyError("Incident not found")

        proposal = _find_proposal(
            _get_proposals(record),
            proposal_id,
        )

        if proposal is None:
            raise KeyError("Patch proposal not found")

        if proposal.get("staging_status") != "staging":
            raise ValueError(
                "Proposal does not have an active staging reservation"
            )

        now = _timestamp()
        history = proposal.setdefault("staging_history", [])

        if not isinstance(history, list):
            raise RuntimeError("Proposal staging history is invalid")

        proposal["staging_status"] = "staging_failed"
        proposal["staging_failure"] = error
        proposal["staging_failed_at"] = now

        history.append({
            "status": "staging_failed",
            "timestamp": now,
            "error": error,
        })

        record["updated_at"] = now
        _save_store(store)

        return proposal


def reserve_patch_verification(incident_id, proposal_id):
    """
    Reserve an approved and staged proposal for isolated verification.

    Failed and timed-out verification attempts can be retried.
    A proposal that has passed verification cannot be run again.
    """
    with _lock:
        store = _load_store()
        record = store["incidents"].get(incident_id)

        if record is None:
            raise KeyError("Incident not found")

        proposal = _find_proposal(
            _get_proposals(record),
            proposal_id,
        )

        if proposal is None:
            raise KeyError("Patch proposal not found")

        if proposal.get("review_status") != "approved":
            raise ValueError(
                "Only approved patch proposals can be verified"
            )

        if proposal.get("staging_status") != "staged":
            raise ValueError(
                "Patch proposal must be staged before verification"
            )

        if proposal.get("verification_status") in (
            ACTIVE_VERIFICATION_STATUSES
        ):
            raise ValueError(
                "Patch proposal verification is already in progress"
            )

        if proposal.get("verification_status") == "passed":
            raise ValueError(
                "Patch proposal has already passed verification"
            )

        if not proposal.get("workspace_path"):
            raise ValueError("Staged workspace path is missing")

        staged_files = proposal.get("staged_files")

        if not isinstance(staged_files, list) or not staged_files:
            raise ValueError("Staged file list is missing or invalid")

        history = proposal.setdefault("verification_history", [])

        if not isinstance(history, list):
            raise RuntimeError(
                "Proposal verification history is invalid"
            )

        now = _timestamp()

        proposal["verification_status"] = "verifying"
        proposal["verification_started_at"] = now
        proposal.pop("verification_failure", None)

        history.append({
            "status": "verifying",
            "timestamp": now,
        })

        record["updated_at"] = now
        _save_store(store)

        return proposal


def complete_patch_verification(
    incident_id,
    proposal_id,
    verification_result,
):
    """
    Persist the outcome of isolated Docker verification.

    A test failure or timeout is a verification result, not an
    infrastructure exception.
    """
    if not isinstance(verification_result, dict):
        raise ValueError(
            "Verification result must be a dictionary"
        )

    status = verification_result.get("status")

    if status not in FINAL_VERIFICATION_STATUSES:
        raise ValueError(
            "Verification status must be passed, failed, or timed_out"
        )

    duration = verification_result.get("duration_seconds", 0)

    if (
        isinstance(duration, bool)
        or not isinstance(duration, (int, float))
        or duration < 0
    ):
        raise ValueError("Verification duration must be non-negative")

    summary = verification_result.get("summary", "")
    output = verification_result.get("output", "")
    return_code = verification_result.get("return_code")

    if not isinstance(summary, str):
        raise ValueError("Verification summary must be a string")

    if not isinstance(output, str):
        raise ValueError("Verification output must be a string")

    if return_code is not None and (
        isinstance(return_code, bool) or not isinstance(return_code, int)
    ):
        raise ValueError("Verification return code must be an integer")

    with _lock:
        store = _load_store()
        record = store["incidents"].get(incident_id)

        if record is None:
            raise KeyError("Incident not found")

        proposal = _find_proposal(
            _get_proposals(record),
            proposal_id,
        )

        if proposal is None:
            raise KeyError("Patch proposal not found")

        if proposal.get("verification_status") != "verifying":
            raise ValueError(
                "Proposal does not have an active verification reservation"
            )

        history = proposal.setdefault("verification_history", [])

        if not isinstance(history, list):
            raise RuntimeError(
                "Proposal verification history is invalid"
            )

        now = _timestamp()

        result = {
            "status": status,
            "timestamp": now,
            "summary": summary[:1000],
            "output": output[-12000:],
            "duration_seconds": round(float(duration), 3),
            "return_code": return_code,
        }

        proposal["verification_status"] = status
        proposal["verification_result"] = result
        proposal["verified_at"] = now

        history.append(result.copy())

        # Verification never applies a patch to the original repository.
        safety = proposal.setdefault("safety", {})

        if not isinstance(safety, dict):
            raise RuntimeError("Proposal safety metadata is invalid")

        safety["patch_applied"] = False
        safety["original_repository_modified"] = False
        safety["verification_executed_in_docker"] = True

        record["updated_at"] = now
        _save_store(store)

        return proposal


def fail_patch_verification(
    incident_id,
    proposal_id,
    error,
):
    """
    Record a verification infrastructure failure.

    The failed attempt remains retryable unless a later verification passes.
    """
    if not isinstance(error, str) or not error.strip():
        error = "Patch verification infrastructure failed"

    error = error.strip()[:1000]

    with _lock:
        store = _load_store()
        record = store["incidents"].get(incident_id)

        if record is None:
            raise KeyError("Incident not found")

        proposal = _find_proposal(
            _get_proposals(record),
            proposal_id,
        )

        if proposal is None:
            raise KeyError("Patch proposal not found")

        if proposal.get("verification_status") != "verifying":
            raise ValueError(
                "Proposal does not have an active verification reservation"
            )

        history = proposal.setdefault("verification_history", [])

        if not isinstance(history, list):
            raise RuntimeError(
                "Proposal verification history is invalid"
            )

        now = _timestamp()

        proposal["verification_status"] = "failed"
        proposal["verification_failure"] = error
        proposal["verification_failed_at"] = now

        history.append({
            "status": "failed",
            "timestamp": now,
            "error": error,
        })

        record["updated_at"] = now
        _save_store(store)

        return proposal
