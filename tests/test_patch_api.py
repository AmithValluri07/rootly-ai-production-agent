
import pytest
from fastapi.testclient import TestClient

import app.agent.state_machine as state_machine
import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(state_machine, "DATA_DIR", tmp_path)
    monkeypatch.setattr(
        state_machine,
        "STORE_PATH",
        tmp_path / "incidents.json",
    )

    return TestClient(main.app)


def create_completed_incident():
    incident_id = "test-incident-001"

    state_machine.create_incident(
        incident_id=incident_id,
        title="Application price calculation failure",
        severity="high",
    )

    state_machine.transition_incident(
        incident_id,
        "analyzing",
    )

    state_machine.transition_incident(
        incident_id,
        "completed",
        details={
            "evidence": {
                "category": "application_runtime",
                "source_analysis": {
                    "status": "completed",
                    "source_analysis": [
                        {"file": "app/service.py"}
                    ],
                },
            },
            "assessment": {
                "likely_root_cause": "None values in collection",
                "confidence": 0.9,
            },
        },
    )

    return incident_id


def fake_generated_proposal():
    return {
        "status": "proposal_generated",
        "provider": {
            "provider": "test",
            "mode": "mock",
        },
        "summary": "Handle None values.",
        "root_cause": "Collection contains None.",
        "confidence": 0.95,
        "patches": [],
        "tests_to_run": [],
        "limitations": [],
        "safety": {
            "source_files_modified": False,
            "commands_executed": False,
            "patch_applied": False,
            "human_approval_required": True,
        },
    }


def generate_test_proposal(client, monkeypatch, incident_id):
    def fake_generator(**kwargs):
        return fake_generated_proposal()

    monkeypatch.setattr(
        main,
        "generate_patch_proposal",
        fake_generator,
    )

    response = client.post(
        f"/incidents/{incident_id}/patch-proposals"
    )

    assert response.status_code == 200

    return response.json()


def test_create_and_retrieve_patch_proposal(client, monkeypatch):
    incident_id = create_completed_incident()
    captured = {}

    def fake_generator(evidence, assessment, repository_root):
        captured["evidence"] = evidence
        captured["assessment"] = assessment
        return fake_generated_proposal()

    monkeypatch.setattr(
        main,
        "generate_patch_proposal",
        fake_generator,
    )

    response = client.post(
        f"/incidents/{incident_id}/patch-proposals"
    )

    assert response.status_code == 200

    proposal = response.json()

    assert proposal["incident_id"] == incident_id
    assert proposal["review_status"] == "pending"
    assert proposal["review_history"] == []
    assert proposal["status"] == "proposal_generated"
    assert proposal["safety"]["patch_applied"] is False

    assert captured["assessment"]["confidence"] == 0.9

    collection_response = client.get(
        f"/incidents/{incident_id}/patch-proposals"
    )

    assert collection_response.status_code == 200

    collection = collection_response.json()

    assert collection["total"] == 1
    assert collection["proposals"][0]["proposal_id"] == (
        proposal["proposal_id"]
    )

    detail_response = client.get(
        f"/incidents/{incident_id}/patch-proposals/"
        f"{proposal['proposal_id']}"
    )

    assert detail_response.status_code == 200
    assert detail_response.json()["review_status"] == "pending"

    incident = state_machine.get_incident(incident_id)

    assert incident["status"] == "completed"
    assert incident["investigation"]["assessment"]["confidence"] == 0.9


def test_reject_patch_generation_for_missing_incident(client):
    response = client.post(
        "/incidents/nonexistent/patch-proposals"
    )

    assert response.status_code == 404


def test_reject_patch_generation_for_incomplete_incident(client):
    state_machine.create_incident(
        "incomplete-incident",
        "Unfinished incident",
        "medium",
    )

    response = client.post(
        "/incidents/incomplete-incident/patch-proposals"
    )

    assert response.status_code == 409


def test_reject_patch_generation_when_evidence_is_missing(client):
    incident_id = create_completed_incident()
    incident = state_machine.get_incident(incident_id)

    incident["investigation"] = {
        "assessment": {
            "likely_root_cause": "Unknown",
        }
    }

    state_machine._save_store({
        "incidents": {
            incident_id: incident,
        }
    })

    response = client.post(
        f"/incidents/{incident_id}/patch-proposals"
    )

    assert response.status_code == 409


def test_return_404_for_unknown_proposal(client):
    incident_id = create_completed_incident()

    response = client.get(
        f"/incidents/{incident_id}/patch-proposals/unknown-proposal"
    )

    assert response.status_code == 404


def test_return_422_when_patch_validation_fails(client, monkeypatch):
    incident_id = create_completed_incident()

    def failing_generator(**kwargs):
        raise ValueError(
            "No eligible Python source files were inspected"
        )

    monkeypatch.setattr(
        main,
        "generate_patch_proposal",
        failing_generator,
    )

    response = client.post(
        f"/incidents/{incident_id}/patch-proposals"
    )

    assert response.status_code == 422
    assert "No eligible Python source files" in response.json()["detail"]


def test_block_second_pending_proposal_but_allow_after_rejection(
    client,
    monkeypatch,
):
    incident_id = create_completed_incident()
    generation_calls = []

    def fake_generator(**kwargs):
        generation_calls.append(True)
        return fake_generated_proposal()

    monkeypatch.setattr(
        main,
        "generate_patch_proposal",
        fake_generator,
    )

    first_response = client.post(
        f"/incidents/{incident_id}/patch-proposals"
    )

    assert first_response.status_code == 200
    first_proposal = first_response.json()

    second_response = client.post(
        f"/incidents/{incident_id}/patch-proposals"
    )

    assert second_response.status_code == 409
    assert len(generation_calls) == 1

    rejection_response = client.post(
        f"/incidents/{incident_id}/patch-proposals/"
        f"{first_proposal['proposal_id']}/reject",
        json={
            "reviewer": "amith",
            "reason": "The proposed change needs further investigation.",
        },
    )

    assert rejection_response.status_code == 200
    assert rejection_response.json()["review_status"] == "rejected"

    third_response = client.post(
        f"/incidents/{incident_id}/patch-proposals"
    )

    assert third_response.status_code == 200
    assert third_response.json()["review_status"] == "pending"
    assert len(generation_calls) == 2

    proposals = state_machine.get_patch_proposals(incident_id)

    assert len(proposals) == 2
    assert proposals[0]["review_status"] == "rejected"
    assert proposals[1]["review_status"] == "pending"


def test_failed_generation_releases_reservation(client, monkeypatch):
    incident_id = create_completed_incident()

    def failing_generator(**kwargs):
        raise RuntimeError("Provider unavailable")

    monkeypatch.setattr(
        main,
        "generate_patch_proposal",
        failing_generator,
    )

    response = client.post(
        f"/incidents/{incident_id}/patch-proposals"
    )

    assert response.status_code == 503
    assert state_machine.get_patch_proposals(incident_id) == []


def test_reservation_blocks_another_generation(client):
    incident_id = create_completed_incident()

    state_machine.reserve_patch_proposal(
        incident_id,
        "reserved-proposal-001",
    )

    response = client.post(
        f"/incidents/{incident_id}/patch-proposals"
    )

    assert response.status_code == 409

    proposals = state_machine.get_patch_proposals(incident_id)

    assert len(proposals) == 1
    assert proposals[0]["review_status"] == "generating"


def test_approve_pending_proposal_and_record_audit_history(
    client,
    monkeypatch,
):
    incident_id = create_completed_incident()

    proposal = generate_test_proposal(
        client,
        monkeypatch,
        incident_id,
    )

    response = client.post(
        f"/incidents/{incident_id}/patch-proposals/"
        f"{proposal['proposal_id']}/approve",
        json={
            "reviewer": "amith",
            "note": "Reviewed the proposed change.",
        },
    )

    assert response.status_code == 200

    reviewed = response.json()

    assert reviewed["review_status"] == "approved"
    assert reviewed["reviewed_by"] == "amith"
    assert reviewed["reviewed_at"]
    assert reviewed["review_note"] == "Reviewed the proposed change."

    assert len(reviewed["review_history"]) == 1

    event = reviewed["review_history"][0]

    assert event["decision"] == "approved"
    assert event["reviewer"] == "amith"
    assert event["reason"] == "Reviewed the proposed change."
    assert event["timestamp"]

    assert reviewed["safety"]["patch_applied"] is False
    assert reviewed["safety"]["human_approval_required"] is True


def test_reject_pending_proposal_and_record_reason(
    client,
    monkeypatch,
):
    incident_id = create_completed_incident()

    proposal = generate_test_proposal(
        client,
        monkeypatch,
        incident_id,
    )

    response = client.post(
        f"/incidents/{incident_id}/patch-proposals/"
        f"{proposal['proposal_id']}/reject",
        json={
            "reviewer": "amith",
            "reason": "Patch does not handle negative prices.",
        },
    )

    assert response.status_code == 200

    reviewed = response.json()

    assert reviewed["review_status"] == "rejected"
    assert reviewed["reviewed_by"] == "amith"
    assert reviewed["rejection_reason"] == (
        "Patch does not handle negative prices."
    )

    assert reviewed["review_history"] == [
        {
            "decision": "rejected",
            "reviewer": "amith",
            "timestamp": reviewed["reviewed_at"],
            "reason": "Patch does not handle negative prices.",
        }
    ]

    assert reviewed["safety"]["patch_applied"] is False


def test_prevent_repeated_approval(client, monkeypatch):
    incident_id = create_completed_incident()

    proposal = generate_test_proposal(
        client,
        monkeypatch,
        incident_id,
    )

    url = (
        f"/incidents/{incident_id}/patch-proposals/"
        f"{proposal['proposal_id']}/approve"
    )

    first = client.post(
        url,
        json={"reviewer": "amith"},
    )

    second = client.post(
        url,
        json={"reviewer": "another-reviewer"},
    )

    assert first.status_code == 200
    assert second.status_code == 409
    assert "Only pending proposals" in second.json()["detail"]

    saved = state_machine.get_patch_proposal(
        incident_id,
        proposal["proposal_id"],
    )

    assert saved["review_status"] == "approved"
    assert len(saved["review_history"]) == 1


def test_prevent_review_after_approval_or_rejection(
    client,
    monkeypatch,
):
    incident_id = create_completed_incident()

    proposal = generate_test_proposal(
        client,
        monkeypatch,
        incident_id,
    )

    approve_url = (
        f"/incidents/{incident_id}/patch-proposals/"
        f"{proposal['proposal_id']}/approve"
    )

    client.post(
        approve_url,
        json={"reviewer": "amith"},
    )

    reject_url = (
        f"/incidents/{incident_id}/patch-proposals/"
        f"{proposal['proposal_id']}/reject"
    )

    response = client.post(
        reject_url,
        json={
            "reviewer": "amith",
            "reason": "Attempted second review.",
        },
    )

    assert response.status_code == 409


def test_review_unknown_incident_returns_404(client):
    response = client.post(
        "/incidents/missing/patch-proposals/missing/approve",
        json={"reviewer": "amith"},
    )

    assert response.status_code == 404


def test_review_unknown_proposal_returns_404(client):
    incident_id = create_completed_incident()

    response = client.post(
        f"/incidents/{incident_id}/patch-proposals/"
        "missing/approve",
        json={"reviewer": "amith"},
    )

    assert response.status_code == 404


def test_rejection_requires_reason(client, monkeypatch):
    incident_id = create_completed_incident()

    proposal = generate_test_proposal(
        client,
        monkeypatch,
        incident_id,
    )

    response = client.post(
        f"/incidents/{incident_id}/patch-proposals/"
        f"{proposal['proposal_id']}/reject",
        json={"reviewer": "amith"},
    )

    assert response.status_code == 422

    saved = state_machine.get_patch_proposal(
        incident_id,
        proposal["proposal_id"],
    )

    assert saved["review_status"] == "pending"


def test_reject_blank_reviewer(client, monkeypatch):
    incident_id = create_completed_incident()

    proposal = generate_test_proposal(
        client,
        monkeypatch,
        incident_id,
    )

    response = client.post(
        f"/incidents/{incident_id}/patch-proposals/"
        f"{proposal['proposal_id']}/approve",
        json={"reviewer": "   "},
    )

    assert response.status_code == 409
    assert "Reviewer identity is required" in response.json()["detail"]

    saved = state_machine.get_patch_proposal(
        incident_id,
        proposal["proposal_id"],
    )

    assert saved["review_status"] == "pending"
