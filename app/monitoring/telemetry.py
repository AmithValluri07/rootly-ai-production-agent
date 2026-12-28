import logging
import os
from threading import Lock

from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter, SimpleSpanProcessor

logger = logging.getLogger(__name__)

_provider: TracerProvider | None = None
_httpx_instrumented = False
_lock = Lock()


def setup_telemetry() -> TracerProvider:
    """Configure application tracing once per process."""

    global _provider, _httpx_instrumented

    with _lock:
        if _provider is not None:
            return _provider

        resource = Resource.create(
            {
                "service.name": os.getenv(
                    "OTEL_SERVICE_NAME",
                    "rootly-ai-production-agent",
                ),
                "service.version": "1.0.0",
                "deployment.environment": os.getenv(
                    "ROOTLY_ENVIRONMENT",
                    "local",
                ),
            }
        )

        provider = TracerProvider(resource=resource)

        otlp_endpoint = (
            os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
            or os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
        )

        if otlp_endpoint:
            try:
                provider.add_span_processor(
                    BatchSpanProcessor(OTLPSpanExporter())
                )
                logger.info("OpenTelemetry OTLP trace export enabled.")
            except Exception:
                logger.exception(
                    "Could not initialize OTLP exporter. "
                    "Continuing without external trace export."
                )

        if os.getenv("ROOTLY_OTEL_CONSOLE", "false").lower() == "true":
            provider.add_span_processor(
                SimpleSpanProcessor(ConsoleSpanExporter())
            )
            logger.info("OpenTelemetry console trace export enabled.")

        trace.set_tracer_provider(provider)
        _provider = provider

        if not _httpx_instrumented:
            try:
                HTTPXClientInstrumentor().instrument()
                _httpx_instrumented = True
            except Exception:
                logger.exception("HTTPX instrumentation could not be enabled.")

        logger.info("Rootly OpenTelemetry tracing initialized.")
        return provider


def instrument_fastapi_app(app: FastAPI) -> None:
    """Instrument the FastAPI application."""

    try:
        FastAPIInstrumentor.instrument_app(app)
        logger.info("FastAPI OpenTelemetry instrumentation enabled.")
    except Exception:
        logger.exception("FastAPI instrumentation could not be enabled.")


def shutdown_telemetry() -> None:
    """Flush and shut down telemetry gracefully."""

    global _provider, _httpx_instrumented

    with _lock:
        if _provider is None:
            return

        try:
            if _httpx_instrumented:
                HTTPXClientInstrumentor().uninstrument()
                _httpx_instrumented = False
        except Exception:
            logger.exception("Could not disable HTTPX instrumentation.")

        try:
            _provider.force_flush(timeout_millis=5000)
            _provider.shutdown()
            logger.info("OpenTelemetry provider shut down.")
        except Exception:
            logger.exception("OpenTelemetry shutdown encountered an error.")
        finally:
            _provider = None