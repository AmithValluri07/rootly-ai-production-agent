
import pytest
from fastapi.testclient import TestClient

from main import app
from app.api import patch_verification


client = TestClient(app)

INCIDENT_ID = "incident-test-001"
PROPOSAL_ID = "proposal-test-001"

ENDPOINT = (
    f"/incidents/{INCIDENT_ID}"
    f"/patch-proposals/{PROPOSAL_ID}/verify"
)


@pytest.fixture
def mock_reservation(monkeypatch):
    proposal = {
        "proposal_id": PROPOSAL_ID,
        "status": "approved",
        "staging_status": "staged",
        "workspace_path": "C:/temp/rootly-staging",
        "staged_files": ["app/example.py"],
    }

    monkeypatch.setattr(
        patch_verification,
        "reserve_patch_verification",
        lambda incident_id, proposal_id: proposal,
    )

    return proposal


def test_verify_patch_success(monkeypatch, mock_reservation):
    verification_result = {
        "status": "passed",
        "summary": "All tests passed.",
        "output": "10 passed",
        "duration_seconds": 2.5,
        "return_code": 0,
        "container_isolated": True,
        "network_disabled": True,
    }

    runner_calls = []

    monkeypatch.setattr(
        patch_verification,
        "get_repository_root",
        lambda: "C:/rootly",
    )

    def fake_runner(**kwargs):
        runner_calls.append(kwargs)
        return verification_result

    monkeypatch.setattr(
        patch_verification,
        "run_patch_verification",
        fake_runner,
    )

    monkeypatch.setattr(
        patch_verification,
        "complete_patch_verification",
        lambda incident_id, proposal_id, result: {
            **mock_reservation,
            "verification_status": result["status"],
        },
    )

    response = client.post(ENDPOINT)

    assert response.status_code == 200

    body = response.json()

    assert body["message"] == "Patch verification completed."
    assert body["incident_id"] == INCIDENT_ID
    assert body["proposal_id"] == PROPOSAL_ID
    assert body["verification"]["status"] == "passed"
    assert body["proposal"]["verification_status"] == "passed"
    assert body["patch_applied"] is False
    assert body["original_repository_modified"] is False

    assert len(runner_calls) == 1
    assert runner_calls[0]["proposal"] is mock_reservation
    assert runner_calls[0]["repository_root"] == "C:/rootly"
    assert runner_calls[0]["timeout_seconds"] == 300


def test_reservation_conflict_returns_409(monkeypatch):
    monkeypatch.setattr(
        patch_verification,
        "reserve_patch_verification",
        lambda *args: (_ for _ in ()).throw(
            ValueError("Patch proposal is not approved.")
        ),
    )

    response = client.post(ENDPOINT)

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Patch proposal is not approved."
    )


def test_missing_proposal_returns_404(monkeypatch):
    monkeypatch.setattr(
        patch_verification,
        "reserve_patch_verification",
        lambda *args: (_ for _ in ()).throw(
            KeyError("Patch proposal not found")
        ),
    )

    response = client.post(ENDPOINT)

    assert response.status_code == 404
    assert response.json()["detail"] == (
        "Patch proposal not found"
    )


def test_unexpected_reservation_error_returns_500(monkeypatch):
    monkeypatch.setattr(
        patch_verification,
        "reserve_patch_verification",
        lambda *args: (_ for _ in ()).throw(
            RuntimeError("Database unavailable")
        ),
    )

    response = client.post(ENDPOINT)

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "Could not reserve patch verification."
    )


def test_invalid_reservation_data_returns_500(monkeypatch):
    runner_calls = []

    monkeypatch.setattr(
        patch_verification,
        "reserve_patch_verification",
        lambda *args: None,
    )

    monkeypatch.setattr(
        patch_verification,
        "run_patch_verification",
        lambda **kwargs: runner_calls.append(kwargs),
    )

    response = client.post(ENDPOINT)

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "Patch verification reservation returned invalid data."
    )
    assert runner_calls == []


def test_docker_failure_returns_503(monkeypatch, mock_reservation):
    monkeypatch.setattr(
        patch_verification,
        "get_repository_root",
        lambda: "C:/rootly",
    )

    monkeypatch.setattr(
        patch_verification,
        "run_patch_verification",
        lambda **kwargs: (_ for _ in ()).throw(
            RuntimeError("Docker unavailable")
        ),
    )

    failed_calls = []

    monkeypatch.setattr(
        patch_verification,
        "fail_patch_verification",
        lambda *args: failed_calls.append(args),
    )

    response = client.post(ENDPOINT)

    assert response.status_code == 503
    assert response.json()["detail"] == (
        "Patch verification infrastructure is unavailable."
    )
    assert len(failed_calls) == 1
    assert failed_calls[0] == (
        INCIDENT_ID,
        PROPOSAL_ID,
        "Docker unavailable",
    )


def test_os_error_returns_503(monkeypatch, mock_reservation):
    monkeypatch.setattr(
        patch_verification,
        "get_repository_root",
        lambda: "C:/rootly",
    )

    monkeypatch.setattr(
        patch_verification,
        "run_patch_verification",
        lambda **kwargs: (_ for _ in ()).throw(
            OSError("Docker executable unavailable")
        ),
    )

    failed_calls = []

    monkeypatch.setattr(
        patch_verification,
        "fail_patch_verification",
        lambda *args: failed_calls.append(args),
    )

    response = client.post(ENDPOINT)

    assert response.status_code == 503
    assert len(failed_calls) == 1


def test_unexpected_error_returns_500(monkeypatch, mock_reservation):
    monkeypatch.setattr(
        patch_verification,
        "get_repository_root",
        lambda: "C:/rootly",
    )

    monkeypatch.setattr(
        patch_verification,
        "run_patch_verification",
        lambda **kwargs: (_ for _ in ()).throw(
            ValueError("Unexpected verification error")
        ),
    )

    failed_calls = []

    monkeypatch.setattr(
        patch_verification,
        "fail_patch_verification",
        lambda *args: failed_calls.append(args),
    )

    response = client.post(ENDPOINT)

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "Patch verification could not be completed."
    )
    assert len(failed_calls) == 1


def test_verification_result_is_persisted(
    monkeypatch,
    mock_reservation,
):
    verification_result = {
        "status": "failed",
        "summary": "Tests failed.",
        "output": "1 failed, 9 passed",
        "duration_seconds": 4.2,
        "return_code": 1,
        "container_isolated": True,
        "network_disabled": True,
    }

    persisted = {}

    monkeypatch.setattr(
        patch_verification,
        "get_repository_root",
        lambda: "C:/rootly",
    )

    monkeypatch.setattr(
        patch_verification,
        "run_patch_verification",
        lambda **kwargs: verification_result,
    )

    def fake_complete(incident_id, proposal_id, result):
        persisted.update(result)
        return {
            **mock_reservation,
            "verification_status": result["status"],
        }

    monkeypatch.setattr(
        patch_verification,
        "complete_patch_verification",
        fake_complete,
    )

    response = client.post(ENDPOINT)

    assert response.status_code == 200
    assert persisted["status"] == "failed"
    assert persisted["return_code"] == 1
    assert persisted["summary"] == "Tests failed."


def test_persistence_error_marks_verification_failed(
    monkeypatch,
    mock_reservation,
):
    monkeypatch.setattr(
        patch_verification,
        "get_repository_root",
        lambda: "C:/rootly",
    )

    monkeypatch.setattr(
        patch_verification,
        "run_patch_verification",
        lambda **kwargs: {
            "status": "passed",
            "summary": "All tests passed.",
            "output": "10 passed",
            "duration_seconds": 2.0,
            "return_code": 0,
        },
    )

    monkeypatch.setattr(
        patch_verification,
        "complete_patch_verification",
        lambda *args: (_ for _ in ()).throw(
            ValueError("Could not persist result")
        ),
    )

    failed_calls = []

    monkeypatch.setattr(
        patch_verification,
        "fail_patch_verification",
        lambda *args: failed_calls.append(args),
    )

    response = client.post(ENDPOINT)

    assert response.status_code == 500
    assert len(failed_calls) == 1
    assert failed_calls[0][2] == "Could not persist result"


def test_failure_persistence_error_does_not_mask_503(
    monkeypatch,
    mock_reservation,
):
    monkeypatch.setattr(
        patch_verification,
        "get_repository_root",
        lambda: "C:/rootly",
    )

    monkeypatch.setattr(
        patch_verification,
        "run_patch_verification",
        lambda **kwargs: (_ for _ in ()).throw(
            RuntimeError("Docker unavailable")
        ),
    )

    monkeypatch.setattr(
        patch_verification,
        "fail_patch_verification",
        lambda *args: (_ for _ in ()).throw(
            RuntimeError("Database unavailable")
        ),
    )

    response = client.post(ENDPOINT)

    assert response.status_code == 503
    assert response.json()["detail"] == (
        "Patch verification infrastructure is unavailable."
    )


