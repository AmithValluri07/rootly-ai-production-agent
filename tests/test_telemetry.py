import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry import trace

from app.monitoring import telemetry

from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)


@pytest.fixture(autouse=True)
def reset_telemetry(monkeypatch):
    """Keep telemetry tests isolated from environment configuration."""

    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)
    monkeypatch.delenv("ROOTLY_OTEL_CONSOLE", raising=False)

    telemetry._provider = None
    telemetry._httpx_instrumented = False

    yield

    telemetry.shutdown_telemetry()


def test_setup_telemetry_creates_provider():
    provider = telemetry.setup_telemetry()

    assert provider is not None
    assert provider is telemetry._provider


def test_setup_telemetry_is_idempotent():
    first = telemetry.setup_telemetry()
    second = telemetry.setup_telemetry()

    assert first is second


def test_fastapi_instrumentation_does_not_break_requests():
    telemetry.setup_telemetry()

    app = FastAPI()

    @app.get("/health")
    def health():
        return {"status": "ok"}

    telemetry.instrument_fastapi_app(app)

    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_shutdown_telemetry_clears_provider():
    telemetry.setup_telemetry()

    assert telemetry._provider is not None

    telemetry.shutdown_telemetry()

    assert telemetry._provider is None


def test_shutdown_without_initialization_is_safe():
    telemetry.shutdown_telemetry()

    assert telemetry._provider is None

def test_fastapi_request_generates_exported_span():
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))

    app = FastAPI()

    @app.get("/health")
    def health():
        return {"status": "ok"}

    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=provider,
    )

    try:
        with TestClient(app) as client:
            response = client.get("/health")

        assert response.status_code == 200

        spans = exporter.get_finished_spans()

        assert len(spans) >= 1
        assert any(
            span.attributes.get("http.route") == "/health"
            for span in spans
        )
    finally:
        FastAPIInstrumentor.uninstrument_app(app)
        provider.shutdown()