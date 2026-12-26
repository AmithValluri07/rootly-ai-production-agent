
import pytest

from app.agent import orchestrator


@pytest.fixture
def setup_orchestrator(monkeypatch):
    """Replace external dependencies with predictable test doubles."""

    transitions = []
    captured = {}

    monkeypatch.setattr(
        orchestrator,
        "uuid4",
        lambda: "test-incident-id",
    )

    monkeypatch.setattr(
        orchestrator,
        "create_incident",
        lambda **kwargs: captured.update(kwargs),
    )

    def fake_transition(incident_id, status, details=None):
        transitions.append(
            {
                "incident_id": incident_id,
                "status": status,
                "details": details,
            }
        )

    monkeypatch.setattr(
        orchestrator,
        "transition_incident",
        fake_transition,
    )

    monkeypatch.setattr(
        orchestrator,
        "analyze_logs",
        lambda error: {
            "category": "database_connectivity",
            "summary": "Database connection failed",
            "error_line": error,
        },
    )

    monkeypatch.setattr(
        orchestrator,
        "analyze_source_code",
        lambda **kwargs: {
            "repository": "test-repository",
            "frames_found": 1,
            "frames_analyzed": 1,
            "frames_skipped": 0,
            "source_analysis": [
                {"file": "app.py", "line": 10}
            ],
            "skipped_frames": [],
        },
    )

    # Prevent real embedding generation and database retrieval.
    monkeypatch.setattr(
        orchestrator,
        "search_similar_incidents",
        lambda **kwargs: [],
    )

    # Prevent real embedding generation and database persistence.
    monkeypatch.setattr(
        orchestrator,
        "save_incident_memory",
        lambda **kwargs: {
            "status": "saved",
            "test_mode": True,
        },
    )

    monkeypatch.setattr(
        orchestrator,
        "analyze_with_fallback",
        lambda evidence: (
            {
                "likely_root_cause": "Database connection refused",
                "confidence": 0.9,
                "reasoning": "The database rejected the connection.",
                "recommended_actions": [
                    "Check database availability."
                ],
            },
            {"provider": "offline", "mode": "test"},
        ),
    )

    return {
        "transitions": transitions,
        "captured": captured,
    }


@pytest.fixture
def incident_data():
    return {
        "title": "Database connection failure",
        "description": "The payment service cannot connect to the database.",
        "severity": "high",
        "error_message": "Connection refused",
    }


def test_successful_investigation(setup_orchestrator, incident_data):
    result = orchestrator.investigate_incident(incident_data)

    assert result["incident_id"] == "test-incident-id"
    assert result["status"] == "investigation_completed"

    assert result["agent"]["provider"] == "offline"

    evidence = result["investigation"]["evidence"]

    assert evidence["category"] == "database_connectivity"
    assert evidence["source_analysis"]["frames_analyzed"] == 1

    assert result["investigation"]["assessment"]["confidence"] == 0.9

    assert result["safety"]["patch_generated"] is False
    assert result["safety"]["tests_executed"] is False
    assert result["safety"]["human_approval_required"] is True

    assert result["memory"]["retrieval"]["results_found"] == 0
    assert result["memory"]["storage"]["test_mode"] is True

    transitions = setup_orchestrator["transitions"]

    assert [item["status"] for item in transitions] == [
        "analyzing",
        "completed",
    ]


def test_source_analysis_failure_does_not_stop_investigation(
    monkeypatch,
    setup_orchestrator,
    incident_data,
):
    def fail_source_analysis(**kwargs):
        raise RuntimeError("Simulated source analysis failure")

    monkeypatch.setattr(
        orchestrator,
        "analyze_source_code",
        fail_source_analysis,
    )

    result = orchestrator.investigate_incident(incident_data)

    assert result["status"] == "investigation_completed"

    source_result = result["investigation"]["evidence"]["source_analysis"]

    assert source_result["status"] == "unavailable"
    assert source_result["frames_analyzed"] == 0

    assert setup_orchestrator["transitions"][-1]["status"] == "completed"


def test_llm_failure_marks_incident_as_failed(
    monkeypatch,
    setup_orchestrator,
    incident_data,
):
    def fail_llm(evidence):
        raise RuntimeError("Simulated provider failure")

    monkeypatch.setattr(
        orchestrator,
        "analyze_with_fallback",
        fail_llm,
    )

    with pytest.raises(RuntimeError):
        orchestrator.investigate_incident(incident_data)

    transitions = setup_orchestrator["transitions"]

    assert [item["status"] for item in transitions] == [
        "analyzing",
        "failed",
    ]

    assert transitions[-1]["details"]["reason"] == (
        "Investigation execution failed"
    )


def test_incident_metadata_is_persisted(
    setup_orchestrator,
    incident_data,
):
    orchestrator.investigate_incident(incident_data)

    captured = setup_orchestrator["captured"]

    assert captured["incident_id"] == "test-incident-id"
    assert captured["title"] == "Database connection failure"
    assert captured["severity"] == "high"
