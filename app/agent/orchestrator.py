
import logging
import os
from pathlib import Path
from uuid import uuid4

from app.tools.log_analyzer import analyze_logs
from app.tools.code_analyzer import analyze_source_code
from app.llm.provider import analyze_with_fallback
from app.agent.state_machine import (
    create_incident,
    transition_incident,
)


logger = logging.getLogger(__name__)

# The repository is configured by the server, never by an API caller.
DEFAULT_REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def get_repository_root() -> Path:
    configured_path = os.getenv("ROOTLY_REPOSITORY_PATH")

    if configured_path:
        return Path(configured_path).expanduser()

    return DEFAULT_REPOSITORY_ROOT


def investigate_incident(incident) -> dict:
    """
    Coordinates the incident investigation workflow.

    Steps:
    1. Normalize incident input.
    2. Create and persist the incident.
    3. Move incident to analyzing state.
    4. Extract evidence from logs.
    5. Inspect source code referenced by Python stack traces.
    6. Analyze combined evidence using Gemini, Groq, or offline fallback.
    7. Store the investigation result.
    """

    incident_data = (
        incident.model_dump()
        if hasattr(incident, "model_dump")
        else incident
    )

    incident_id = str(uuid4())

    create_incident(
        incident_id=incident_id,
        title=incident_data["title"],
        severity=incident_data["severity"],
    )

    transition_incident(
        incident_id,
        "analyzing",
    )

    try:
        # Step 1: Extract structured evidence from incident logs.
        evidence = analyze_logs(
            incident_data["error_message"]
        )

        # Step 2: Inspect source code referenced by stack traces.
        try:
            source_result = analyze_source_code(
                raw_logs=incident_data["error_message"],
                repository_root=get_repository_root(),
            )

            source_result["status"] = "completed"

        except Exception as exc:
            # Source inspection is supplementary. Its failure must not
            # prevent the existing log-based investigation from working.
            logger.warning(
                "Source analysis failed: %s",
                type(exc).__name__,
            )

            source_result = {
                "status": "unavailable",
                "frames_found": 0,
                "frames_analyzed": 0,
                "frames_skipped": 0,
                "source_analysis": [],
                "skipped_frames": [],
                "reason": "Source inspection could not be completed",
            }

        # The existing LLM providers already receive the complete
        # evidence dictionary, so they now receive source context too.
        evidence["source_analysis"] = source_result

        # Step 3: Analyze combined log and source evidence.
        assessment, provider_info = analyze_with_fallback(
            evidence
        )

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

        # Step 4: Persist the completed investigation.
        transition_incident(
            incident_id,
            "completed",
            details=result["investigation"],
        )

        return result

    except Exception:
        transition_incident(
            incident_id,
            "failed",
            details={
                "reason": "Investigation execution failed"
            },
        )

        raise
