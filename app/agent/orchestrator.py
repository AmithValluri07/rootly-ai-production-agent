
import json
import logging
import os
from pathlib import Path
from uuid import uuid4

from app.tools.log_analyzer import analyze_logs
from app.tools.code_analyzer import analyze_source_code
from app.llm.provider import analyze_with_fallback
from app.memory.retriever import search_similar_incidents
from app.memory.store import save_incident_memory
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


def _normalize_assessment(assessment) -> dict:
    """Convert an assessment into a dictionary when possible."""

    if isinstance(assessment, dict):
        return assessment

    if hasattr(assessment, "model_dump"):
        return assessment.model_dump()

    return {}


def _extract_assessment_text(assessment: dict, keys: tuple) -> str:
    """Extract a useful text field from the LLM assessment."""

    for key in keys:
        value = assessment.get(key)

        if value is None:
            continue

        if isinstance(value, str):
            return value.strip()

        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False, default=str)

        return str(value)

    return ""


def investigate_incident(incident) -> dict:
    """
    Coordinates the complete incident investigation workflow.

    Steps:
    1. Normalize incident input.
    2. Create and persist the incident.
    3. Move incident to analyzing state.
    4. Extract evidence from logs.
    5. Retrieve similar historical incidents from Neon.
    6. Inspect source code referenced by Python stack traces.
    7. Analyze combined evidence using Gemini, Groq, or offline fallback.
    8. Persist the completed investigation.
    9. Store the completed incident in long-term memory.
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

        # Step 2: Retrieve similar historical incidents.
        memory_query = " ".join(
            [
                incident_data.get("title", ""),
                incident_data.get("description", ""),
                incident_data.get("error_message", ""),
            ]
        ).strip()

        try:
            similar_incidents = search_similar_incidents(
                query=memory_query,
                limit=5,
            )

            memory_retrieval = {
                "status": "completed",
                "results_found": len(similar_incidents),
            }

        except Exception as exc:
            logger.warning(
                "Historical memory retrieval failed: %s",
                type(exc).__name__,
            )

            similar_incidents = []

            memory_retrieval = {
                "status": "unavailable",
                "results_found": 0,
                "reason": "Historical memory search could not be completed",
            }

        evidence["historical_incidents"] = similar_incidents

        # Step 3: Inspect source code referenced by stack traces.
        try:
            source_result = analyze_source_code(
                raw_logs=incident_data["error_message"],
                repository_root=get_repository_root(),
            )

            source_result["status"] = "completed"

        except Exception as exc:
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

        evidence["source_analysis"] = source_result

        # Step 4: Analyze logs, source code, and historical memories.
        assessment, provider_info = analyze_with_fallback(
            evidence
        )

        assessment_data = _normalize_assessment(assessment)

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
            "memory": {
                "retrieval": memory_retrieval,
                "similar_incidents": similar_incidents,
                "storage": {
                    "status": "pending",
                },
            },
            "safety": {
                "patch_generated": False,
                "tests_executed": False,
                "human_approval_required": True,
            },
        }

        # Step 5: Persist the completed investigation.
        transition_incident(
            incident_id,
            "completed",
            details=result["investigation"],
        )

        # Step 6: Store the completed investigation in long-term memory.
        # Memory storage failure must not invalidate a completed investigation.
        try:
            root_cause = _extract_assessment_text(
                assessment_data,
                (
                    "root_cause",
                    "likely_root_cause",
                    "probable_root_cause",
                    "cause",
                ),
            )

            resolution = _extract_assessment_text(
                assessment_data,
                (
                    "resolution",
                    "suggested_resolution",
                    "recommended_resolution",
                    "remediation",
                    "recommended_actions",
                    "recommendations",
                ),
            )

            category = evidence.get("category", "")

            if not isinstance(category, str):
                category = ""

            storage_result = save_incident_memory(
                incident_id=incident_id,
                title=incident_data["title"],
                description=incident_data["description"],
                severity=incident_data["severity"],
                category=category,
                error_message=incident_data["error_message"],
                root_cause=root_cause,
                resolution=resolution,
                metadata={
                    "agent_provider": provider_info,
                    "source_analysis_status": source_result["status"],
                    "retrieved_memories": len(similar_incidents),
                },
            )

            result["memory"]["storage"] = storage_result

        except Exception as exc:
            logger.warning(
                "Incident memory storage failed: %s",
                type(exc).__name__,
            )

            result["memory"]["storage"] = {
                "status": "unavailable",
                "reason": "Incident memory could not be saved",
            }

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
