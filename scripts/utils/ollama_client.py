"""Small Ollama client shared by the study scripts (Framework only).

Ollama answers one request at a time, so a lesson being written in the background would hold up the
grading of an answer. Requests made inside `background()` therefore give way: they wait while a normal
request is open, and one that is already running is cancelled and sent again afterwards.
"""
import json
import re
import sys
import threading
from contextlib import contextmanager

import requests

OLLAMA_BASE = "http://localhost:11434"
OLLAMA_URL = f"{OLLAMA_BASE}/api/generate"
OLLAMA_MODEL = "qwen4"
TIMEOUT = 180  # a cold model start is slow
MAX_INTERRUPTIONS = 2  # per background request, so that it gets its turn in the end

_thread = threading.local()
_turn = threading.Condition()
_foreground = 0  # normal requests open right now


@contextmanager
def background():
    """Requests from this thread, inside the block, give way to those of other threads."""
    _thread.background = True
    try:
        yield
    finally:
        _thread.background = False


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
    global _foreground
    payload = {"model": OLLAMA_MODEL, "prompt": prompt, "stream": False, "format": "json",
               "options": {"temperature": temperature}}
    if getattr(_thread, "background", False):
        return _generate_in_background({**payload, "stream": True}, timeout)
    with _turn:
        _foreground += 1
    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=timeout)
        response.raise_for_status()
        return response.json()["response"].strip()
    finally:
        with _turn:
            _foreground -= 1
            _turn.notify_all()


def _generate_in_background(payload, timeout):
    """Streamed, so that it can be dropped halfway: closing the connection makes Ollama stop writing."""
    interruptions = 0
    while True:
        with _turn:
            _turn.wait_for(lambda: not _foreground)
        parts = []
        with requests.post(OLLAMA_URL, json=payload, timeout=timeout, stream=True) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if _foreground and interruptions < MAX_INTERRUPTIONS:
                    break
                part = json.loads(line) if line else {}
                if part.get("error"):
                    raise requests.exceptions.HTTPError(f"Ollama: {part['error']}")
                parts.append(part.get("response", ""))
                if part.get("done"):
                    return "".join(parts).strip()
            else:
                raise requests.exceptions.ConnectionError("Ollama stopped in the middle of a reply")
        interruptions += 1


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
