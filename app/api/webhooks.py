
import json
import logging
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from app.agent.orchestrator import investigate_incident
from app.api.schemas import IncidentCreate

logger = logging.getLogger(__name__)

router = APIRouter()

EVENT_STORE_PATH = Path("data") / "webhook_events.json"
_event_lock = threading.RLock()

EVENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _timestamp():
    return datetime.now(timezone.utc).isoformat()


def _load_event_store():
    if not EVENT_STORE_PATH.exists():
        return {"events": {}}

    try:
        store = json.loads(
            EVENT_STORE_PATH.read_text(encoding="utf-8")
        )

        if (
            not isinstance(store, dict)
            or not isinstance(store.get("events"), dict)
        ):
            raise ValueError("Invalid webhook event store")

        return store

    except (json.JSONDecodeError, OSError, ValueError) as exc:
        raise RuntimeError(
            "Webhook event store is unreadable"
        ) from exc


def _save_event_store(store):
    EVENT_STORE_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path = EVENT_STORE_PATH.with_name(
        f"{EVENT_STORE_PATH.stem}.{uuid4().hex}.tmp"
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

        os.replace(temporary_path, EVENT_STORE_PATH)

    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _reserve_event(event_id):
    """Persist an event reservation before starting investigation."""
    with _event_lock:
        store = _load_event_store()
        events = store["events"]
        existing = events.get(event_id)

        if existing:
            status = existing.get("status")

            if status in {"processing", "completed"}:
                return {
                    "duplicate": True,
                    "event": existing,
                }

        now = _timestamp()

        attempts = (
            existing.get("attempts", 0) + 1
            if isinstance(existing, dict)
            else 1
        )

        event = {
            "event_id": event_id,
            "status": "processing",
            "attempts": attempts,
            "created_at": (
                existing.get("created_at", now)
                if isinstance(existing, dict)
                else now
            ),
            "updated_at": now,
        }

        events[event_id] = event
        _save_event_store(store)

        return {
            "duplicate": False,
            "event": event,
        }


def _complete_event(event_id, incident):
    with _event_lock:
        store = _load_event_store()
        event = store["events"].get(event_id)

        if event is None:
            raise RuntimeError("Webhook event reservation not found")

        event["status"] = "completed"
        event["incident"] = jsonable_encoder(incident)
        event["updated_at"] = _timestamp()

        _save_event_store(store)


def _fail_event(event_id):
    with _event_lock:
        store = _load_event_store()
        event = store["events"].get(event_id)

        if event is None:
            return

        event["status"] = "failed"
        event["error"] = "Incident investigation failed"
        event["updated_at"] = _timestamp()

        _save_event_store(store)


@router.post("/webhooks/incidents")
def receive_incident_webhook(
    incident: IncidentCreate,
    webhook_token: str | None = Header(
        default=None,
        alias="X-Webhook-Token",
    ),
    event_id: str | None = Header(
        default=None,
        alias="X-Event-ID",
    ),
):
    """Receive an authenticated, deduplicated incident event."""

    expected_token = os.getenv("ROOTLY_WEBHOOK_SECRET")

    if not expected_token:
        raise HTTPException(
            status_code=503,
            detail="Webhook integration is not configured",
        )

    if not webhook_token or not __import__("hmac").compare_digest(
        webhook_token,
        expected_token,
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid webhook authentication",
        )

    if not event_id or not EVENT_ID_PATTERN.fullmatch(event_id):
        raise HTTPException(
            status_code=400,
            detail="A valid X-Event-ID header is required",
        )

    try:
        reservation = _reserve_event(event_id)

        if reservation["duplicate"]:
            existing = reservation["event"]

            if existing["status"] == "completed":
                return {
                    "received": True,
                    "source": "webhook",
                    "duplicate": True,
                    "event_id": event_id,
                    "incident": existing.get("incident"),
                }

            return JSONResponse(
                status_code=202,
                content={
                    "received": True,
                    "duplicate": True,
                    "event_id": event_id,
                    "status": "processing",
                    "message": "This event is already being processed",
                },
            )

        result = investigate_incident(incident)
        _complete_event(event_id, result)

        return {
            "received": True,
            "source": "webhook",
            "duplicate": False,
            "event_id": event_id,
            "incident": result,
        }

    except HTTPException:
        raise

    except Exception:
        try:
            _fail_event(event_id)
        except Exception:
            logger.exception(
                "Could not persist webhook event failure"
            )

        logger.exception(
            "Webhook incident processing failed for event %s",
            event_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Incident investigation could not be completed",
        )
