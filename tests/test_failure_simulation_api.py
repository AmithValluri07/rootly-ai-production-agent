from fastapi.testclient import TestClient

from main import app
from app.api import failure_simulations


client = TestClient(app)


def test_list_failure_simulations():
    response = client.get("/failure-simulations")

    assert response.status_code == 200
    data = response.json()

    assert data["total"] == 4
    assert len(data["scenarios"]) == 4


def test_run_failure_simulation_creates_incident(monkeypatch):
    captured = {}

    def fake_investigate_incident(incident):
        captured["incident"] = incident
        return {
            "incident_id": "test-simulation-incident",
            "status": "investigation_completed",
        }

    monkeypatch.setattr(
        failure_simulations,
        "investigate_incident",
        fake_investigate_incident,
    )

    response = client.post(
        "/failure-simulations/unhandled_exception/run"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["simulation"]["simulated"] is True
    assert data["simulation"]["scenario_id"] == "unhandled_exception"
    assert data["incident"]["incident_id"] == "test-simulation-incident"

    incident = captured["incident"]

    assert incident.title == "Unhandled application exception"
    assert incident.severity == "high"
    assert "RuntimeError" in incident.error_message
    assert "synthetic failure simulation" in incident.description


def test_unknown_failure_scenario_returns_404():
    response = client.post(
        "/failure-simulations/unknown_failure/run"
    )

    assert response.status_code == 404
    assert "Unknown failure scenario" in response.json()["detail"]