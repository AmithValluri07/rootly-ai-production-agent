import pytest
from fastapi.testclient import TestClient

import main
from app.agent import state_machine as sm
from app.api import patch_staging


@pytest.fixture
def client_and_proposal(tmp_path, monkeypatch):
    monkeypatch.setattr(sm, "DATA_DIR", tmp_path)
    monkeypatch.setattr(sm, "STORE_PATH", tmp_path / "incidents.json")

    incident_id = "incident-stage-api-001"
    proposal_id = "proposal-stage-api-001"

    sm.create_incident(
        incident_id=incident_id,
        title="API request failures",
        severity="high",
    )
    sm.transition_incident(incident_id, "analyzing")
    sm.transition_incident(
        incident_id,
        "completed",
        details={"evidence": {}, "assessment": {}},
    )

    proposal = {
        "proposal_id": proposal_id,
        "incident_id": incident_id,
        "review_status": "pending",
        "review_history": [],
        "patches": [{"file_path": "app/service.py"}],
        "safety": {
            "patch_applied": False,
            "human_approval_required": True,
        },
    }
    sm.create_patch_proposal(incident_id, proposal)

    monkeypatch.setattr(
        patch_staging,
        "get_repository_root",
        lambda: tmp_path,
    )

    return (
        TestClient(main.app),
        incident_id,
        proposal_id,
        tmp_path,
        monkeypatch,
    )


def _approve(incident_id, proposal_id):
    return sm.review_patch_proposal(
        incident_id=incident_id,
        proposal_id=proposal_id,
        decision="approved",
        reviewer="api-test-reviewer",
    )


def test_stage_endpoint_rejects_unapproved_proposal(client_and_proposal):
    client, incident_id, proposal_id, _, _ = client_and_proposal

    response = client.post(
        f"/incidents/{incident_id}/patch-proposals/{proposal_id}/stage"
    )

    assert response.status_code == 409
    assert "approved" in response.json()["detail"].lower()


def test_stage_endpoint_persists_successful_staging(client_and_proposal):
    client, incident_id, proposal_id, tmp_path, monkeypatch = client_and_proposal
    _approve(incident_id, proposal_id)

    workspace = tmp_path / "rootly-patch-api-test"
    workspace.mkdir()

    stage_result = {
        "status": "staged",
        "workspace_path": str(workspace),
        "staged_files": ["app/service.py"],
        "safety": {
            "original_repository_modified": False,
            "workspace_files_modified": True,
            "commands_executed": False,
            "tests_executed": False,
        },
    }
    monkeypatch.setattr(
        patch_staging,
        "stage_approved_patch_proposal",
        lambda **kwargs: stage_result,
    )

    response = client.post(
        f"/incidents/{incident_id}/patch-proposals/{proposal_id}/stage"
    )

    assert response.status_code == 200
    body = response.json()
    assert body["staging_status"] == "staged"
    assert body["workspace_path"] == str(workspace)
    assert body["staged_files"] == ["app/service.py"]
    assert body["safety"]["patch_applied"] is False
    assert body["safety"]["original_repository_modified"] is False
    assert body["safety"]["commands_executed"] is False
    assert body["safety"]["tests_executed"] is False

    persisted = sm.get_patch_proposal(incident_id, proposal_id)
    assert persisted["staging_status"] == "staged"


def test_stage_endpoint_records_validation_failure(client_and_proposal):
    client, incident_id, proposal_id, _, monkeypatch = client_and_proposal
    _approve(incident_id, proposal_id)

    monkeypatch.setattr(
        patch_staging,
        "stage_approved_patch_proposal",
        lambda **kwargs: (_ for _ in ()).throw(
            ValueError("Source file changed after proposal generation")
        ),
    )

    response = client.post(
        f"/incidents/{incident_id}/patch-proposals/{proposal_id}/stage"
    )

    assert response.status_code == 422
    persisted = sm.get_patch_proposal(incident_id, proposal_id)
    assert persisted["staging_status"] == "staging_failed"
    assert "Source file changed" in persisted["staging_failure"]


def test_stage_endpoint_records_provider_or_filesystem_failure(
    client_and_proposal,
):
    client, incident_id, proposal_id, _, monkeypatch = client_and_proposal
    _approve(incident_id, proposal_id)

    monkeypatch.setattr(
        patch_staging,
        "stage_approved_patch_proposal",
        lambda **kwargs: (_ for _ in ()).throw(OSError("private path detail")),
    )

    response = client.post(
        f"/incidents/{incident_id}/patch-proposals/{proposal_id}/stage"
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Patch staging is currently unavailable"

    persisted = sm.get_patch_proposal(incident_id, proposal_id)
    assert persisted["staging_status"] == "staging_failed"
    assert persisted["staging_failure"] == "Patch staging could not be completed"
    assert "private path detail" not in response.text


def test_stage_endpoint_rejects_duplicate_staging(client_and_proposal):
    client, incident_id, proposal_id, _, _ = client_and_proposal
    _approve(incident_id, proposal_id)
    sm.reserve_patch_staging(incident_id, proposal_id)

    response = client.post(
        f"/incidents/{incident_id}/patch-proposals/{proposal_id}/stage"
    )

    assert response.status_code == 409
    assert "already in progress" in response.json()["detail"].lower()
