
import logging
from contextlib import asynccontextmanager

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.api.schemas import IncidentCreate

from app.agent.orchestrator import (
    investigate_incident,
)

from app.agent.state_machine import (
    get_incident,
    list_incidents,
    get_patch_proposals,
    get_patch_proposal,
    review_patch_proposal,
)

from app.agent.patch_service import (
    create_patch_proposal_for_incident,
)

# Preserve compatibility with existing tests that mock
# main.generate_patch_proposal.
from app.tools.patch_generator import generate_patch_proposal

from app.tools.failure_simulator import simulate_failure

from app.api.patch_staging import (
    router as patch_staging_router,
)

from app.api.patch_verification import (
    router as patch_verification_router,
)

from app.api.webhooks import (
    router as webhook_router,
)

from app.api.failure_simulations import (
    router as failure_simulations_router,
)

from app.api.recovery_reports import (
    router as recovery_reports_router,
)

from app.monitoring.telemetry import (
    instrument_fastapi_app,
    setup_telemetry,
    shutdown_telemetry,
)


logger = logging.getLogger(__name__)


# ---------------------------------------------------------
# APPLICATION LIFESPAN AND OPENTELEMETRY
# ---------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize and gracefully shut down application telemetry."""

    setup_telemetry()
    instrument_fastapi_app(app)

    try:
        yield
    finally:
        shutdown_telemetry()


# ---------------------------------------------------------
# FASTAPI APPLICATION
# ---------------------------------------------------------

app = FastAPI(
    title="Rootly AI Production Agent",
    description=(
        "AI-powered production incident investigation, "
        "automated recovery orchestration, and safe patch verification"
    ),
    version="1.0.0",
    lifespan=lifespan,
)


# ---------------------------------------------------------
# API ROUTERS
# ---------------------------------------------------------

app.include_router(patch_staging_router)
app.include_router(patch_verification_router)
app.include_router(webhook_router)
app.include_router(failure_simulations_router)
app.include_router(recovery_reports_router)


# ---------------------------------------------------------
# REQUEST MODELS
# ---------------------------------------------------------

class PatchApprovalRequest(BaseModel):
    reviewer: str = Field(min_length=1, max_length=120)
    note: str | None = Field(default=None, max_length=2000)


class PatchRejectionRequest(BaseModel):
    reviewer: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=1, max_length=2000)


# ---------------------------------------------------------
# SHARED HELPERS
# ---------------------------------------------------------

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


def _extract_incident_id(incident):
    """Extract the persisted incident ID from an investigation result."""

    if isinstance(incident, dict):
        incident_data = incident

    elif hasattr(incident, "model_dump"):
        incident_data = incident.model_dump()

    else:
        raise HTTPException(
            status_code=500,
            detail="Investigation returned an invalid incident response",
        )

    incident_id = (
        incident_data.get("incident_id")
        or incident_data.get("id")
    )

    if not incident_id:
        raise HTTPException(
            status_code=500,
            detail="Investigation response does not contain an incident ID",
        )

    return str(incident_id)


def _build_simulated_error_message(simulation: dict) -> str:
    """Preserve the synthetic exception and its original traceback."""

    error_type = simulation["error_type"]
    error_message = simulation["error_message"]
    traceback_text = simulation.get("traceback", "")

    result = f"{error_type}: {error_message}"

    if traceback_text:
        result += f"\n\nTraceback:\n{traceback_text}"

    return result


# ---------------------------------------------------------
# HOME
# ---------------------------------------------------------

@app.get("/")
def home():
    return {
        "application": "Rootly AI Production Agent",
        "status": "online",
        "message": "Detect. Investigate. Resolve. Verify.",
    }


# ---------------------------------------------------------
# INCIDENT MANAGEMENT
# ---------------------------------------------------------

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


# ---------------------------------------------------------
# PATCH PROPOSAL GENERATION
# ---------------------------------------------------------

@app.post("/incidents/{incident_id}/patch-proposals")
def create_incident_patch_proposal(incident_id: str):
    """
    Generate and persist a pending patch proposal.

    The generator is passed explicitly to preserve compatibility
    with existing tests that mock main.generate_patch_proposal.
    """

    return create_patch_proposal_for_incident(
        incident_id,
        generator=generate_patch_proposal,
    )


# ---------------------------------------------------------
# PATCH PROPOSAL RETRIEVAL
# ---------------------------------------------------------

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


# ---------------------------------------------------------
# HUMAN APPROVAL
# ---------------------------------------------------------

@app.post(
    "/incidents/{incident_id}/patch-proposals/{proposal_id}/approve"
)
def approve_incident_patch_proposal(
    incident_id: str,
    proposal_id: str,
    request: PatchApprovalRequest,
):
    """Approve a proposal for controlled staging and verification."""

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


# ---------------------------------------------------------
# RECOVERY ORCHESTRATOR
# ---------------------------------------------------------

@app.post(
    "/recovery-orchestrations/{scenario_id}/run"
)
def run_recovery_orchestration(scenario_id: str):
    """
    Run the initial recovery workflow:

    1. Simulate a controlled failure.
    2. Preserve its traceback.
    3. Investigate the generated incident.
    4. Generate a patch proposal.
    5. Stop and wait for human approval.

    This endpoint never automatically approves or applies patches.
    """

    # Step 1: Simulate a controlled failure.
    try:
        simulation = simulate_failure(scenario_id)

    except ValueError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    # Step 2: Build the incident input with traceback evidence.
    incident_input = IncidentCreate(
        title=simulation["title"],
        description=(
            f"{simulation['description']} "
            "This is a controlled synthetic failure simulation. "
            f"Simulation ID: {simulation['simulation_id']}. "
            f"Category: {simulation['category']}."
        ),
        severity=simulation["severity"],
        error_message=_build_simulated_error_message(simulation),
    )

    # Step 3: Investigate the incident.
    incident = investigate_incident(incident_input)

    incident_id = _extract_incident_id(incident)

    # Step 4: Generate a pending patch proposal.
    proposal = create_patch_proposal_for_incident(
        incident_id,
        generator=generate_patch_proposal,
    )

    # Step 5: Stop for mandatory human approval.
    return {
        "orchestration": {
            "scenario_id": scenario_id,
            "incident_id": incident_id,
            "proposal_id": proposal["proposal_id"],
            "status": "awaiting_human_approval",
            "message": (
                "Investigation and patch generation completed. "
                "Human approval is required before staging."
            ),
        },
        "simulation": simulation,
        "incident": incident,
        "patch_proposal": proposal,
        "next_actions": {
            "approval": (
                f"/incidents/{incident_id}/patch-proposals/"
                f"{proposal['proposal_id']}/approve"
            ),
            "rejection": (
                f"/incidents/{incident_id}/patch-proposals/"
                f"{proposal['proposal_id']}/reject"
            ),
            "staging": (
                f"/incidents/{incident_id}/patch-proposals/"
                f"{proposal['proposal_id']}/stage"
            ),
            "verification": (
                f"/incidents/{incident_id}/patch-proposals/"
                f"{proposal['proposal_id']}/verify"
            ),
            "recovery_report": (
                f"/incidents/{incident_id}/patch-proposals/"
                f"{proposal['proposal_id']}/report"
            ),
        },
        "safety": {
            "human_approval_required": True,
            "automatic_approval": False,
            "patch_applied": False,
            "original_repository_modified": False,
        },
    }
