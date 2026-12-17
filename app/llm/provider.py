
import logging

from app.llm import gemini, groq
from app.llm.stub import analyze_evidence

logger = logging.getLogger(__name__)


def analyze_with_fallback(evidence: dict):
    providers = [
        ("gemini", gemini.analyze),
        ("groq", groq.analyze),
    ]

    for name, provider in providers:
        try:
            assessment = provider(evidence)

            return assessment, {
                "provider": name,
                "mode": "live",
            }

        except Exception as exc:
            # Never log credentials or raw request headers.
            logger.warning(
                "%s provider failed: %s",
                name,
                type(exc).__name__,
            )

    assessment = analyze_evidence(evidence)

    return assessment, {
        "provider": "offline_stub",
        "mode": "deterministic",
    }
