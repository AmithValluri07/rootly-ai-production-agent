
import json
import os

import httpx


def analyze(evidence: dict) -> dict:
    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise RuntimeError("Gemini API key is not configured")

    model = os.getenv(
        "GEMINI_MODEL",
        "gemini-3.5-flash-lite",
    )

    prompt = f"""
You are Rootly, an AI production incident investigator.

Analyze only the supplied evidence.
Do not invent logs, code, infrastructure details or root causes.
Clearly distinguish confirmed evidence from hypotheses.
Confidence must be a number between 0 and 1.

Return a JSON object with exactly these fields:
- likely_root_cause: string
- confidence: number between 0 and 1
- reasoning: string
- recommended_actions: array of strings

Incident evidence:
{json.dumps(evidence)}
"""

    url = (
        "https://generativelanguage.googleapis.com/"
        f"v1beta/models/{model}:generateContent"
    )

    response = httpx.post(
        url,
        params={"key": api_key},
        json={
            "contents": [
                {
                    "parts": [
                        {"text": prompt}
                    ]
                }
            ],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            },
        },
        timeout=httpx.Timeout(
            90.0,
            connect=15.0,
        ),
    )

    response.raise_for_status()

    data = response.json()

    candidates = data.get("candidates", [])

    if not candidates:
        raise ValueError("Gemini returned no response candidates")

    parts = candidates[0].get("content", {}).get("parts", [])

    if not parts or "text" not in parts[0]:
        raise ValueError("Gemini returned an empty response")

    result = json.loads(parts[0]["text"])

    _validate(result)

    return result


def _validate(result: dict) -> None:
    required = {
        "likely_root_cause",
        "confidence",
        "reasoning",
        "recommended_actions",
    }

    if not isinstance(result, dict):
        raise ValueError("Gemini response must be a JSON object")

    if not required.issubset(result):
        raise ValueError("Gemini assessment is missing required fields")

    if not isinstance(result["likely_root_cause"], str):
        raise ValueError("Invalid root cause")

    if not isinstance(result["reasoning"], str):
        raise ValueError("Invalid reasoning")

    confidence = result["confidence"]

    if (
        isinstance(confidence, bool)
        or not isinstance(confidence, (int, float))
        or not 0 <= confidence <= 1
    ):
        raise ValueError("Confidence must be a number between 0 and 1")

    if (
        not isinstance(result["recommended_actions"], list)
        or not all(
            isinstance(action, str)
            for action in result["recommended_actions"]
        )
    ):
        raise ValueError("Recommended actions must be a list of strings")
