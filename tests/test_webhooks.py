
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


def test_webhook_rejects_request_when_secret_is_not_configured(
    client,
    monkeypatch,
    valid_payload,
):
    monkeypatch.delenv("ROOTLY_WEBHOOK_SECRET", raising=False)

    response = client.post(
        "/webhooks/incidents",
        json=valid_payload,
        headers={"X-Webhook-Token": "any-token"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == (
        "Webhook integration is not configured"
    )


def test_webhook_rejects_invalid_token(
    client,
    monkeypatch,
    valid_payload,
):
    monkeypatch.setenv(
        "ROOTLY_WEBHOOK_SECRET",
        "test-secret",
    )

    response = client.post(
        "/webhooks/incidents",
        json=valid_payload,
        headers={"X-Webhook-Token": "wrong-secret"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == (
        "Invalid webhook authentication"
    )


def test_webhook_requires_authentication(
    client,
    monkeypatch,
    valid_payload,
):
    monkeypatch.setenv(
        "ROOTLY_WEBHOOK_SECRET",
        "test-secret",
    )

    response = client.post(
        "/webhooks/incidents",
        json=valid_payload,
    )

    assert response.status_code == 401


def test_webhook_accepts_authenticated_incident(
    client,
    monkeypatch,
    valid_payload,
):
    monkeypatch.setenv(
        "ROOTLY_WEBHOOK_SECRET",
        "test-secret",
    )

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
        headers={"X-Webhook-Token": "test-secret"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "received": True,
        "source": "webhook",
        "incident": expected_result,
    }

    assert len(calls) == 1
    assert calls[0].title == valid_payload["title"]
    assert calls[0].severity == "high"


def test_webhook_rejects_invalid_incident_payload(
    client,
    monkeypatch,
):
    monkeypatch.setenv(
        "ROOTLY_WEBHOOK_SECRET",
        "test-secret",
    )

    response = client.post(
        "/webhooks/incidents",
        json={
            "title": "Bad",
            "description": "Short",
            "severity": "urgent",
            "error_message": "",
        },
        headers={"X-Webhook-Token": "test-secret"},
    )

    assert response.status_code == 422


def test_webhook_returns_error_when_investigation_fails(
    client,
    monkeypatch,
    valid_payload,
):
    monkeypatch.setenv(
        "ROOTLY_WEBHOOK_SECRET",
        "test-secret",
    )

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
        headers={"X-Webhook-Token": "test-secret"},
    )

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "Incident investigation could not be completed"
    )
