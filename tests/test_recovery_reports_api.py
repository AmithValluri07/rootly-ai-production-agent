from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from main import app
from app.api import recovery_reports


client = TestClient(app)

INCIDENT_ID = "incident-report-test-001"
PROPOSAL_ID = "proposal-report-test-001"

ENDPOINT = (
    f"/incidents/{INCIDENT_ID}"
    f"/patch-proposals/{PROPOSAL_ID}/report"
)


@pytest.fixture
def report_records():
    incident = {
        "incident_id": INCIDENT_ID,
        "title": "Order discount calculation failure",
        "status": "completed",
        "investigation": {
            "assessment": {
                "root_cause": "Incorrect discount calculation",
            },
        },
    }

    proposal = {
        "incident_id": INCIDENT_ID,
        "proposal_id": PROPOSAL_ID,
        "review_status": "approved",
        "review_history": [
            {
                "decision": "approved",
                "reviewer": "Project owner",
            },
        ],
        "staging_status": "staged",
        "staging_history": [
            {
                "status": "staged",
            },
        ],
        "verification_status": "passed",
        "verification_result": {
            "status": "passed",
            "summary": "All verification tests passed.",
            "output": "131 passed",
            "duration_seconds": 23.78,
            "return_code": 0,
        },
        "verification_history": [
            {
                "status": "passed",
            },
        ],
        "safety": {
            "human_approval_required": True,
            "patch_applied": False,
            "verification_executed_in_docker": True,
        },
        "staging_safety": {
            "original_repository_modified": False,
        },
    }

    return incident, proposal


@pytest.fixture
def mock_report_records(monkeypatch, report_records):
    incident, proposal = report_records

    monkeypatch.setattr(
        recovery_reports,
        "get_incident",
        lambda incident_id: incident,
    )

    monkeypatch.setattr(
        recovery_reports,
        "get_patch_proposal",
        lambda incident_id, proposal_id: proposal,
    )

    return incident, proposal


def test_recovery_report_returns_complete_lifecycle(
    mock_report_records,
):
    response = client.get(ENDPOINT)

    assert response.status_code == 200

    body = response.json()

    assert body["report_version"] == "1.0"
    assert body["report_type"] == "incident_recovery_report"

    assert body["incident_id"] == INCIDENT_ID
    assert body["proposal_id"] == PROPOSAL_ID

    assert body["recovery_status"] == (
        "verified_pending_application"
    )

    assert body["incident"]["title"] == (
        "Order discount calculation failure"
    )

    assert body["lifecycle"]["review_status"] == "approved"
    assert body["lifecycle"]["staging_status"] == "staged"
    assert body["lifecycle"]["verification_status"] == "passed"

    assert body["lifecycle"]["verification_result"]["return_code"] == 0

    assert body["safety"]["human_approval_required"] is True
    assert body["safety"]["patch_applied"] is False
    assert body["safety"]["original_repository_modified"] is False
    assert body["safety"]["verification_executed_in_docker"] is True

    assert "Manual application" in body["next_action"]


def test_recovery_report_does_not_mutate_records(
    mock_report_records,
):
    incident, proposal = mock_report_records

    original_incident = deepcopy(incident)
    original_proposal = deepcopy(proposal)

    response = client.get(ENDPOINT)

    assert response.status_code == 200
    assert incident == original_incident
    assert proposal == original_proposal


def test_recovery_report_returns_404_for_missing_incident(
    monkeypatch,
):
    monkeypatch.setattr(
        recovery_reports,
        "get_incident",
        lambda incident_id: None,
    )

    response = client.get(ENDPOINT)

    assert response.status_code == 404
    assert response.json()["detail"] == "Incident not found"


def test_recovery_report_returns_404_for_missing_proposal(
    monkeypatch,
    report_records,
):
    incident, _ = report_records

    monkeypatch.setattr(
        recovery_reports,
        "get_incident",
        lambda incident_id: incident,
    )

    monkeypatch.setattr(
        recovery_reports,
        "get_patch_proposal",
        lambda incident_id, proposal_id: None,
    )

    response = client.get(ENDPOINT)

    assert response.status_code == 404
    assert response.json()["detail"] == "Patch proposal not found"


def test_recovery_report_handles_pending_human_review(
    monkeypatch,
    report_records,
):
    incident, proposal = report_records

    proposal["review_status"] = "pending"
    proposal["staging_status"] = "not_staged"
    proposal["verification_status"] = None
    proposal.pop("verification_result", None)

    monkeypatch.setattr(
        recovery_reports,
        "get_incident",
        lambda incident_id: incident,
    )

    monkeypatch.setattr(
        recovery_reports,
        "get_patch_proposal",
        lambda incident_id, proposal_id: proposal,
    )

    response = client.get(ENDPOINT)

    assert response.status_code == 200

    body = response.json()

    assert body["recovery_status"] == "awaiting_human_review"
    assert body["next_action"] == "Human review is required."
    assert body["safety"]["patch_applied"] is False
