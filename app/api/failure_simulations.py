
"""API endpoints for controlled failure simulation and incident creation."""

import traceback

from fastapi import APIRouter, HTTPException

from app.api.schemas import IncidentCreate
from app.agent.orchestrator import investigate_incident
from app.agent.patch_service import create_patch_proposal_for_incident
from app.tools.failure_simulator import SCENARIOS, simulate_failure
from demo_order_service.order_service import process_order

router = APIRouter(tags=["Failure Simulations"])


@router.get("/failure-simulations")
def get_failure_scenarios():
    """List available synthetic failure scenarios."""
    return {
        "total": len(SCENARIOS),
        "scenarios": [
            {
                "scenario_id": scenario_id,
                **details,
            }
            for scenario_id, details in SCENARIOS.items()
        ],
    }


@router.post("/failure-simulations/{scenario_id}/run")
def run_failure_simulation(scenario_id: str):
    """Simulate a failure and create an incident for investigation."""
    try:
        evidence = simulate_failure(scenario_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    incident_input = IncidentCreate(
        title=evidence["title"],
        description=(
            f"{evidence['description']} "
            "This is a controlled synthetic failure simulation. "
            f"Simulation ID: {evidence['simulation_id']}. "
            f"Category: {evidence['category']}."
        ),
        severity=evidence["severity"],
        error_message=(
            f"{evidence['error_type']}: {evidence['error_message']}\n\n"
            f"Traceback:\n{evidence['traceback']}"
        ),
    )

    incident = investigate_incident(incident_input)

    return {
        "simulation": evidence,
        "incident": incident,
    }


@router.post("/order-demo/recovery/run")
def run_order_demo_recovery():
    """
    Trigger the deliberately faulty order service and create
    an incident plus a patch proposal for human review.
    """
    try:
        process_order(
            order_id="DEMO-1001",
            subtotal=1000.00,
            discount_percent=10,
        )
    except Exception as exc:
        error_traceback = traceback.format_exc()

        incident_input = IncidentCreate(
            title="Order service discount calculation failure",
            description=(
                "The demo order service failed its discount calculation "
                "invariant while processing order DEMO-1001. "
                "Expected a 10 percent discount on a subtotal of 1000.00."
            ),
            severity="high",
            error_message=(
                f"{type(exc).__name__}: {exc}\n\n"
                f"Traceback:\n{error_traceback}"
            ),
        )

        incident = investigate_incident(incident_input)
        incident_id = incident["incident_id"]

        proposal = create_patch_proposal_for_incident(incident_id)

        return {
            "status": "awaiting_human_approval",
            "incident": incident,
            "patch_proposal": proposal,
            "next_actions": {
                "approve": (
                    f"/incidents/{incident_id}/patch-proposals/"
                    f"{proposal['proposal_id']}/approve"
                ),
                "reject": (
                    f"/incidents/{incident_id}/patch-proposals/"
                    f"{proposal['proposal_id']}/reject"
                ),
                "stage": (
                    f"/incidents/{incident_id}/patch-proposals/"
                    f"{proposal['proposal_id']}/stage"
                ),
                "verify": (
                    f"/incidents/{incident_id}/patch-proposals/"
                    f"{proposal['proposal_id']}/verify"
                ),
            },
            "safety": {
                "automatic_approval": False,
                "automatic_application": False,
                "human_approval_required": True,
            },
        }

    raise HTTPException(
        status_code=500,
        detail="The demo order service did not reproduce the expected failure.",
    )
