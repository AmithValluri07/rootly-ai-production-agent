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


def _timestamp():
    return datetime.now(timezone.utc).isoformat()


def _load_store():
    if not STORE_PATH.exists():
        return {"incidents": {}}

    try:
        store = json.loads(
            STORE_PATH.read_text(encoding="utf-8")
        )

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


def _has_active_proposal(proposals):
    return any(
        isinstance(item, dict)
        and item.get("review_status") in ACTIVE_PROPOSAL_STATUSES
        for item in proposals
    )


def reserve_patch_proposal(incident_id, proposal_id):
    """
    Reserve the incident before contacting an LLM provider.

    This prevents duplicate generation requests within this process.
    """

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

        if any(
            isinstance(item, dict)
            and item.get("proposal_id") == proposal_id
            for item in proposals
        ):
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

        if any(
            isinstance(item, dict)
            and item.get("proposal_id") == proposal_id
            for item in proposals
        ):
            raise ValueError("Patch proposal already exists")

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

        for proposal in _get_proposals(record):
            if (
                isinstance(proposal, dict)
                and proposal.get("proposal_id") == proposal_id
            ):
                return proposal

        return None
