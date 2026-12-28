
"""Controlled failure simulator for Rootly AI Production Agent.

All scenarios are synthetic. They do not modify system environment variables,
connect to external services, or change the project repository.
"""

from datetime import datetime, timezone
import traceback
from typing import Any


SCENARIOS = {
    "unhandled_exception": {
        "category": "application",
        "title": "Unhandled application exception",
        "severity": "high",
        "description": "Simulates an unexpected application exception.",
    },
    "bad_environment_variable": {
        "category": "configuration",
        "title": "Missing required environment variable",
        "severity": "high",
        "description": "Simulates application startup with a missing configuration value.",
    },
    "database_timeout": {
        "category": "database",
        "title": "Database connection timeout",
        "severity": "critical",
        "description": "Simulates a database operation exceeding its timeout.",
    },
    "api_contract_mismatch": {
        "category": "integration",
        "title": "External API contract mismatch",
        "severity": "high",
        "description": "Simulates an unexpected API response structure.",
    },
}


def list_failure_scenarios() -> list[dict[str, str]]:
    """Return the available synthetic failure scenarios."""
    return [
        {
            "scenario_id": scenario_id,
            **details,
        }
        for scenario_id, details in SCENARIOS.items()
    ]


def _trigger_failure(scenario_id: str) -> None:
    """Trigger one controlled synthetic failure."""
    if scenario_id == "unhandled_exception":
        raise RuntimeError(
            "Simulated unhandled exception in order processing."
        )

    if scenario_id == "bad_environment_variable":
        raise RuntimeError(
            "Required environment variable 'PAYMENT_API_KEY' is missing."
        )

    if scenario_id == "database_timeout":
        raise TimeoutError(
            "Simulated database query exceeded the connection timeout."
        )

    if scenario_id == "api_contract_mismatch":
        raise TypeError(
            "Expected API response field 'user_id' was not present."
        )

    raise ValueError(f"Unsupported failure scenario: {scenario_id}")


def simulate_failure(scenario_id: str) -> dict[str, Any]:
    """Execute a synthetic failure and return structured incident evidence.

    The exception is intentionally caught and converted into a result so
    callers can safely pass the evidence to Rootly's incident workflow.
    """
    if not isinstance(scenario_id, str) or scenario_id not in SCENARIOS:
        raise ValueError(
            f"Unknown failure scenario: {scenario_id!r}. "
            f"Available scenarios: {', '.join(SCENARIOS)}"
        )

    scenario = SCENARIOS[scenario_id]
    timestamp = datetime.now(timezone.utc).isoformat()

    try:
        _trigger_failure(scenario_id)

    except Exception as exc:
        return {
            "simulation_id": f"sim-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}",
            "scenario_id": scenario_id,
            "category": scenario["category"],
            "title": scenario["title"],
            "severity": scenario["severity"],
            "description": scenario["description"],
            "status": "triggered",
            "simulated": True,
            "timestamp": timestamp,
            "error_type": type(exc).__name__,
            "error_message": str(exc),
            "traceback": "".join(
                traceback.format_exception(type(exc), exc, exc.__traceback__)
            ),
            "source": "rootly_failure_simulator",
        }

    raise RuntimeError(
        f"Scenario '{scenario_id}' completed without triggering a failure."
    )
