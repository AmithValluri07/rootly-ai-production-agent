import hmac
import logging
import os

from fastapi import APIRouter, Header, HTTPException

from app.agent.orchestrator import investigate_incident
from app.api.schemas import IncidentCreate

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/webhooks/incidents")
def receive_incident_webhook(
    incident: IncidentCreate,
    webhook_token: str | None = Header(
        default=None,
        alias="X-Webhook-Token",
    ),
):
    """
    Receive an authenticated incident event from an external application.

    The event enters Rootly's existing investigation pipeline.
    """
    expected_token = os.getenv("ROOTLY_WEBHOOK_SECRET")

    if not expected_token:
        raise HTTPException(
            status_code=503,
            detail="Webhook integration is not configured",
        )

    if not webhook_token or not hmac.compare_digest(
        webhook_token,
        expected_token,
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid webhook authentication",
        )

    try:
        result = investigate_incident(incident)
        return {
            "received": True,
            "source": "webhook",
            "incident": result,
        }

    except Exception:
        logger.exception("Webhook incident investigation failed")
        raise HTTPException(
            status_code=500,
            detail="Incident investigation could not be completed",
        )