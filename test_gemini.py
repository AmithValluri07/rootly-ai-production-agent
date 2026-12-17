
import os
import httpx
from dotenv import load_dotenv

load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")
model = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

if not api_key:
    print("ERROR: GEMINI_API_KEY was not loaded from .env")
    raise SystemExit(1)

url = (
    "https://generativelanguage.googleapis.com/"
    f"v1beta/models/{model}:generateContent"
)

payload = {
    "contents": [
        {
            "parts": [
                {"text": "Reply with exactly: Gemini connection successful"}
            ]
        }
    ],
    "generationConfig": {
        "temperature": 0,
        "maxOutputTokens": 50,
    },
}

print(f"Testing Gemini model: {model}")
print("Sending request...")

try:
    response = httpx.post(
        url,
        params={"key": api_key},
        json=payload,
        timeout=httpx.Timeout(90.0, connect=15.0),
    )

    print("HTTP status:", response.status_code)

    if response.is_success:
        data = response.json()
        answer = data["candidates"][0]["content"]["parts"][0]["text"]
        print("GEMINI SUCCESS:", answer)
    else:
        print("GEMINI API ERROR:")
        print(response.text[:1500])

except httpx.TimeoutException:
    print("GEMINI TIMEOUT: The API did not respond within 90 seconds.")

except httpx.RequestError as exc:
    print("NETWORK ERROR:", type(exc).__name__)

except (KeyError, IndexError, ValueError):
    print("RESPONSE ERROR: Gemini returned an unexpected response.")
