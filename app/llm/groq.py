
import json
import os
import httpx

from app.llm.gemini import _validate


def analyze(evidence: dict) -> dict:
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise RuntimeError("Groq API key is not configured")

    model = os.getenv(
        "GROQ_MODEL",
        "llama-3.3-70b-versatile",
    )

    prompt = f"""
You are Rootly, an AI production incident investigator.

Use only the supplied evidence. Do not invent facts.
Distinguish hypotheses from confirmed findings.
Confidence must be between 0 and 1.

Return a JSON object with:
likely_root_cause, confidence, reasoning, recommended_actions.

Evidence:
{json.dumps(evidence)}
"""

    response = httpx.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "messages": [
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
        },
        timeout=30.0,
    )

    response.raise_for_status()

    content = response.json()["choices"][0]["message"]["content"]
    result = json.loads(content)

    _validate(result)
    return result
