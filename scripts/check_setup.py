"""What `make check` prints: each part of the setup, present or missing, and how to get it.
Changes nothing. Uses the standard library only, so it works before `make deps`."""
import getpass
import importlib.util
import json
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
HOME = Path.home()
PACKAGES = ["requests", "prompt_toolkit", "openpyxl", "starlette", "uvicorn", "httpx"]
SERVICES = ["anki-mandarin-web", "anki-mandarin-bot"]


def run(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def reachable(url, body=None):
    try:
        data = json.dumps(body).encode() if body else None
        with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=3) as r:
            return r.read().decode()
    except OSError:
        return None


def checks():
    """(ok, what, how to fix) for each part."""
    missing = [p for p in PACKAGES if importlib.util.find_spec(p) is None]
    yield not missing, "Python packages", "make deps" + (f"  (missing: {', '.join(missing)})" if missing else "")
    yield bool(shutil.which("npm")), "Node and npm", "install Node 24, e.g. with nvm"
    yield (REPO / "web/dist/index.html").exists(), "web page built", "make web"
    yield "net.ankiweb.Anki" in run("flatpak", "list", "--app", "--columns=application"), "Anki (Flatpak)", \
        "flatpak install flathub net.ankiweb.Anki, then the AnkiConnect add-on (2055492159)"
    anki = reachable("http://localhost:8765", {"action": "version", "version": 6})
    yield anki is not None, "AnkiConnect on :8765", "open Anki (the bot and the web app open it by themselves)"
    tags = reachable("http://localhost:11434/api/tags")
    yield bool(tags) and '"qwen4' in tags, "Ollama with qwen4", "start Ollama" if tags is None else "add the qwen4 model"
    yield (HOME / ".config/anki_mandarin/telegram.json").exists(), "Telegram token", \
        "see scripts/study/README.md, 'From your phone'"
    for s in SERVICES:
        yield run("systemctl", "--user", "is-active", s).strip() == "active", f"service {s}", "make services"
    linger = run("loginctl", "show-user", getpass.getuser(), "-p", "Linger", "--value").strip()
    yield linger == "yes", "services run without a login (linger)", "make services"
    yield ":10000" in run("tailscale", "serve", "status"), "on the tailnet (:10000)", "make tailnet"
    backups = sorted((HOME / "Backups/anki_mandarin").glob("data-*.tar.gz"))
    yield bool(backups), "a backup of data/" + (f" (latest {backups[-1].name})" if backups else ""), "make backup"


def main():
    results = list(checks())
    for ok, what, fix in results:
        print(f"  {'✅' if ok else '❌'} {what}" + ("" if ok else f"  ->  {fix}"))
    missing = sum(not ok for ok, _, _ in results)
    print("\nAll set." if not missing else f"\n{missing} to do.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
