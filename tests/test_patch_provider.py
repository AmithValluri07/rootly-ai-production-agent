
import pytest

from app.llm import patch_provider


VALID_DIFF = """--- a/app/service.py
+++ b/app/service.py
@@ -1,2 +1,2 @@
 def calculate(items):
-    return sum(item.price for item in items)
+    return sum(item.price for item in items if item is not None)
"""


def valid_response():
    return {
        "summary": "Handle None values.",
        "root_cause": "None items cause AttributeError.",
        "confidence": 0.95,
        "patches": [
            {
                "file_path": "app/service.py",
                "diff": VALID_DIFF,
                "explanation": "Skip None items.",
            }
        ],
        "tests_to_run": ["python -m pytest tests -v"],
        "limitations": [],
    }


def invalid_response():
    result = valid_response()
    result["patches"][0]["diff"] = (
        "--- a/app/service.py\n"
        "+++ b/app/service.py\n"
        "def calculate(items):\n"
        "+    return 0\n"
    )
    return result


def test_reject_patch_without_hunk_header():
    with pytest.raises(ValueError, match="hunk header"):
        patch_provider._validate_patch_response(invalid_response())


def test_retry_provider_after_invalid_response(monkeypatch):
    calls = []

    def fake_gemini(prompt):
        calls.append(prompt)

        if len(calls) == 1:
            return invalid_response()

        return valid_response()

    monkeypatch.setattr(
        patch_provider,
        "_generate_with_gemini",
        fake_gemini,
    )

    monkeypatch.setattr(
        patch_provider,
        "_generate_with_groq",
        lambda prompt: pytest.fail("Groq should not be called"),
    )

    result, provider = patch_provider.generate_patch_with_fallback(
        {"source_analysis": []},
        {"likely_root_cause": "None values"},
    )

    assert len(calls) == 2
    assert "YOUR PREVIOUS RESPONSE WAS REJECTED" in calls[1]
    assert result["patches"]
    assert provider["provider"] == "gemini"


def test_fallback_to_groq_after_gemini_invalid_responses(monkeypatch):
    gemini_calls = []
    groq_calls = []

    def fake_gemini(prompt):
        gemini_calls.append(prompt)
        return invalid_response()

    def fake_groq(prompt):
        groq_calls.append(prompt)
        return valid_response()

    monkeypatch.setattr(
        patch_provider,
        "_generate_with_gemini",
        fake_gemini,
    )

    monkeypatch.setattr(
        patch_provider,
        "_generate_with_groq",
        fake_groq,
    )

    result, provider = patch_provider.generate_patch_with_fallback(
        {"source_analysis": []},
        {"likely_root_cause": "None values"},
    )

    assert len(gemini_calls) == 2
    assert len(groq_calls) == 1
    assert result["patches"]
    assert provider["provider"] == "groq"


def test_fail_when_both_providers_return_invalid_responses(monkeypatch):
    monkeypatch.setattr(
        patch_provider,
        "_generate_with_gemini",
        lambda prompt: invalid_response(),
    )

    monkeypatch.setattr(
        patch_provider,
        "_generate_with_groq",
        lambda prompt: invalid_response(),
    )

    with pytest.raises(RuntimeError, match="Patch generation unavailable"):
        patch_provider.generate_patch_with_fallback(
            {"source_analysis": []},
            {"likely_root_cause": "None values"},
        )
