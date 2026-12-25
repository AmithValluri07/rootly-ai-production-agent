
import pytest
from fastapi.testclient import TestClient

import app.api.webhooks as webhooks
import main


@pytest.fixture
def client():
    return TestClient(main.app)


@pytest.fixture
def valid_payload():
    return {
        "title": "Payment service failure",
        "description": "Payment requests are failing intermittently.",
        "severity": "high",
        "error_message": "PaymentGatewayTimeout: request timed out",
    }


@pytest.fixture(autouse=True)
def isolate_event_store(tmp_path, monkeypatch):
    monkeypatch.setattr(
        webhooks,
        "EVENT_STORE_PATH",
        tmp_path / "webhook_events.json",
    )


@pytest.fixture
def auth_headers():
    return {
        "X-Webhook-Token": "test-secret",
        "X-Event-ID": "payment-error-001",
    }


def test_webhook_rejects_request_when_secret_is_not_configured(
    client,
    monkeypatch,
    valid_payload,
    auth_headers,
):
    monkeypatch.delenv("ROOTLY_WEBHOOK_SECRET", raising=False)

    response = client.post(
        "/webhooks/incidents",
        json=valid_payload,
        headers=auth_headers,
    )

    assert response.status_code == 503


def test_webhook_rejects_invalid_token(
    client,
    monkeypatch,
    valid_payload,
    auth_headers,
):
    monkeypatch.setenv("ROOTLY_WEBHOOK_SECRET", "test-secret")

    headers = {
        **auth_headers,
        "X-Webhook-Token": "wrong-secret",
    }

    response = client.post(
        "/webhooks/incidents",
        json=valid_payload,
        headers=headers,
    )

    assert response.status_code == 401


def test_webhook_requires_authentication(
    client,
    monkeypatch,
    valid_payload,
):
    monkeypatch.setenv("ROOTLY_WEBHOOK_SECRET", "test-secret")

    response = client.post(
        "/webhooks/incidents",
        json=valid_payload,
    )

    assert response.status_code == 401


def test_webhook_requires_event_id(
    client,
    monkeypatch,
    valid_payload,
):
    monkeypatch.setenv("ROOTLY_WEBHOOK_SECRET", "test-secret")

    response = client.post(
        "/webhooks/incidents",
        json=valid_payload,
        headers={"X-Webhook-Token": "test-secret"},
    )

    assert response.status_code == 400


def test_webhook_accepts_authenticated_incident(
    client,
    monkeypatch,
    valid_payload,
    auth_headers,
):
    monkeypatch.setenv("ROOTLY_WEBHOOK_SECRET", "test-secret")

    expected_result = {
        "incident_id": "webhook-test-001",
        "status": "completed",
    }

    calls = []

    def fake_investigation(incident):
        calls.append(incident)
        return expected_result

    monkeypatch.setattr(
        webhooks,
        "investigate_incident",
        fake_investigation,
    )

    response = client.post(
        "/webhooks/incidents",
        json=valid_payload,
        headers=auth_headers,
    )

    assert response.status_code == 200
    assert response.json()["duplicate"] is False
    assert response.json()["incident"] == expected_result
    assert len(calls) == 1


def test_duplicate_completed_event_does_not_create_another_incident(
    client,
    monkeypatch,
    valid_payload,
    auth_headers,
):
    monkeypatch.setenv("ROOTLY_WEBHOOK_SECRET", "test-secret")

    calls = []

    def fake_investigation(incident):
        calls.append(incident)
        return {
            "incident_id": "webhook-test-002",
            "status": "completed",
        }

    monkeypatch.setattr(
        webhooks,
        "investigate_incident",
        fake_investigation,
    )

    first = client.post(
        "/webhooks/incidents",
        json=valid_payload,
        headers=auth_headers,
    )

    second = client.post(
        "/webhooks/incidents",
        json=valid_payload,
        headers=auth_headers,
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert len(calls) == 1


def test_different_event_ids_are_processed_separately(
    client,
    monkeypatch,
    valid_payload,
):
    monkeypatch.setenv("ROOTLY_WEBHOOK_SECRET", "test-secret")

    calls = []

    def fake_investigation(incident):
        calls.append(incident)
        return {"status": "completed"}

    monkeypatch.setattr(
        webhooks,
        "investigate_incident",
        fake_investigation,
    )

    for event_id in ("payment-error-001", "payment-error-002"):
        response = client.post(
            "/webhooks/incidents",
            json=valid_payload,
            headers={
                "X-Webhook-Token": "test-secret",
                "X-Event-ID": event_id,
            },
        )
        assert response.status_code == 200

    assert len(calls) == 2


def test_failed_event_can_be_retried(
    client,
    monkeypatch,
    valid_payload,
    auth_headers,
):
    monkeypatch.setenv("ROOTLY_WEBHOOK_SECRET", "test-secret")

    calls = []

    def sometimes_fails(incident):
        calls.append(incident)

        if len(calls) == 1:
            raise RuntimeError("Temporary provider failure")

        return {"status": "completed"}

    monkeypatch.setattr(
        webhooks,
        "investigate_incident",
        sometimes_fails,
    )

    first = client.post(
        "/webhooks/incidents",
        json=valid_payload,
        headers=auth_headers,
    )

    second = client.post(
        "/webhooks/incidents",
        json=valid_payload,
        headers=auth_headers,
    )

    assert first.status_code == 500
    assert second.status_code == 200
    assert len(calls) == 2


def test_webhook_rejects_invalid_incident_payload(
    client,
    monkeypatch,
    auth_headers,
):
    monkeypatch.setenv("ROOTLY_WEBHOOK_SECRET", "test-secret")

    response = client.post(
        "/webhooks/incidents",
        json={
            "title": "Bad",
            "description": "Short",
            "severity": "urgent",
            "error_message": "",
        },
        headers=auth_headers,
    )

    assert response.status_code == 422


def test_webhook_returns_error_when_investigation_fails(
    client,
    monkeypatch,
    valid_payload,
    auth_headers,
):
    monkeypatch.setenv("ROOTLY_WEBHOOK_SECRET", "test-secret")

    def failing_investigation(incident):
        raise RuntimeError("Investigation provider failed")

    monkeypatch.setattr(
        webhooks,
        "investigate_incident",
        failing_investigation,
    )

    response = client.post(
        "/webhooks/incidents",
        json=valid_payload,
        headers=auth_headers,
    )

    assert response.status_code == 500

