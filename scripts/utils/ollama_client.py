"""Small Ollama client shared by the study scripts (Framework only)."""
import json
import re
import sys

import requests

OLLAMA_BASE = "http://localhost:11434"
OLLAMA_URL = f"{OLLAMA_BASE}/api/generate"
OLLAMA_MODEL = "qwen4"
TIMEOUT = 180  # a cold model start is slow


def health_check():
    """True if Ollama answers and the model is installed."""
    try:
        tags = requests.get(f"{OLLAMA_BASE}/api/tags", timeout=5).json()
    except (requests.exceptions.RequestException, ValueError):
        return False
    return any(m.get("name", "").startswith(OLLAMA_MODEL) for m in tags.get("models", []))


def require_ollama():
    if not health_check():
        sys.exit(f"Error: Ollama or model '{OLLAMA_MODEL}' not reachable at {OLLAMA_BASE}. "
                 "This script runs on the Framework only.")


def generate(prompt, timeout=TIMEOUT, temperature=0.4):
    payload = {"model": OLLAMA_MODEL, "prompt": prompt, "stream": False, "format": "json",
               "options": {"temperature": temperature}}
    response = requests.post(OLLAMA_URL, json=payload, timeout=timeout)
    response.raise_for_status()
    return response.json()["response"].strip()


def extract_json(text):
    """Strip ``` fences and surrounding chatter, return the JSON object text."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if start != -1 and end > start else text


def generate_json(prompt, retries=2, temperature=None):
    """Ask for a JSON object; on bad JSON, ask again. Raises ValueError if it never parses.
    A temperature (0 = most repeatable) is passed on only when given."""
    ask = prompt
    extra = {} if temperature is None else {"temperature": temperature}
    for _ in range(retries + 1):
        raw = generate(ask, **extra)
        try:
            return json.loads(extract_json(raw))
        except ValueError:
            ask = prompt + "\n\nYour previous reply was not valid JSON. Reply with only the JSON object."
    raise ValueError("Ollama did not return valid JSON")
