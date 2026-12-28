
import pytest

from app.tools.failure_simulator import (
    SCENARIOS,
    list_failure_scenarios,
    simulate_failure,
)


@pytest.mark.parametrize("scenario_id", list(SCENARIOS))
def test_simulate_failure_returns_structured_evidence(scenario_id):
    result = simulate_failure(scenario_id)

    assert result["scenario_id"] == scenario_id
    assert result["status"] == "triggered"
    assert result["simulated"] is True
    assert result["simulation_id"].startswith("sim-")
    assert result["timestamp"]
    assert result["error_type"]
    assert result["error_message"]
    assert result["traceback"]
    assert result["source"] == "rootly_failure_simulator"


@pytest.mark.parametrize(
    "scenario_id,expected_error",
    [
        ("unhandled_exception", "RuntimeError"),
        ("bad_environment_variable", "RuntimeError"),
        ("database_timeout", "TimeoutError"),
        ("api_contract_mismatch", "TypeError"),
    ],
)
def test_simulate_failure_returns_expected_error_type(
    scenario_id, expected_error
):
    result = simulate_failure(scenario_id)

    assert result["error_type"] == expected_error


def test_list_failure_scenarios_returns_all_scenarios():
    scenarios = list_failure_scenarios()

    assert len(scenarios) == 4
    assert {item["scenario_id"] for item in scenarios} == set(SCENARIOS)


def test_simulate_failure_rejects_unknown_scenario():
    with pytest.raises(ValueError, match="Unknown failure scenario"):
        simulate_failure("unknown_failure")


def test_simulate_failure_rejects_invalid_input():
    with pytest.raises(ValueError, match="Unknown failure scenario"):
        simulate_failure(None)
