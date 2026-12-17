
import json
import threading
from datetime import datetime, timezone
from pathlib import Path


DATA_DIR = Path("data")
STORE_PATH = DATA_DIR / "incidents.json"

_lock = threading.RLock()

ALLOWED_TRANSITIONS = {
    "received": {"analyzing", "failed"},
    "analyzing": {"completed", "failed"},
    "completed": set(),
    "failed": set(),
}


def _timestamp():
    return datetime.now(timezone.utc).isoformat()


def _load_store():
    if not STORE_PATH.exists():
        return {"incidents": {}}

    try:
        return json.loads(STORE_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        raise RuntimeError(
            "Incident store is unreadable. "
            "Preserve the file and investigate before continuing."
        )


def _save_store(store):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    temporary_path = STORE_PATH.with_suffix(".tmp")

    temporary_path.write_text(
        json.dumps(store, indent=2),
        encoding="utf-8",
    )
    temporary_path.replace(STORE_PATH)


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
