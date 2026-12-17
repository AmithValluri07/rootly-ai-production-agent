
from uuid import uuid4

from app.tools.log_analyzer import analyze_logs
from app.llm.provider import analyze_with_fallback
from app.agent.state_machine import (
    create_incident,
    transition_incident,
)


def investigate_incident(incident) -> dict:
    """
    Coordinates the incident investigation workflow.

    Steps:
    1. Normalize incident input.
    2. Create and persist the incident.
    3. Move incident to analyzing state.
    4. Extract evidence from logs.
    5. Analyze evidence using Gemini, Groq, or offline fallback.
    6. Store the investigation result.
    7. Return the completed investigation.
    """

    # Convert Pydantic input into a dictionary.
    incident_data = (
        incident.model_dump()
        if hasattr(incident, "model_dump")
        else incident
    )

    incident_id = str(uuid4())

    # Create incident record.
    create_incident(
        incident_id=incident_id,
        title=incident_data["title"],
        severity=incident_data["severity"],
    )

    # Start investigation.
    transition_incident(
        incident_id,
        "analyzing",
    )

    try:
        # Step 1: Analyze application logs.
        evidence = analyze_logs(
            incident_data["error_message"]
        )

        # Step 2: Analyze evidence using available LLM providers.
        assessment, provider_info = analyze_with_fallback(
            evidence
        )

        # Step 3: Build investigation response.
        result = {
            "incident_id": incident_id,
            "title": incident_data["title"],
            "severity": incident_data["severity"],
            "status": "investigation_completed",

            "agent": provider_info,

            "investigation": {
                "evidence": evidence,
                "assessment": assessment,
            },

            "safety": {
                "patch_generated": False,
                "tests_executed": False,
                "human_approval_required": True,
            },
        }

        # Step 4: Persist completed investigation.
        transition_incident(
            incident_id,
            "completed",
            details=result["investigation"],
        )

        return result

    except Exception:
        # Record failure without exposing internal details.
        transition_incident(
            incident_id,
            "failed",
            details={
                "reason": "Investigation execution failed"
            },
        )

        raise
