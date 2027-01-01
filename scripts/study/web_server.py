"""The lesson in a browser: a small web server for the React app in web/.

    python scripts/study/web_server.py            # http://127.0.0.1:8770, for `tailscale serve`
    python scripts/study/web_server.py --dev      # no Tailscale check, for working on the app locally

It listens on 127.0.0.1 only, so nothing else can reach it, and `tailscale serve` (see the guide)
makes it https://<this computer>.<tailnet>.ts.net:10000 for your own devices. Tailscale adds a
`Tailscale-User-Login` header to every request it passes on from a tailnet device; a request without
it (from Funnel, or another program on this computer) is refused.

The lesson runs in a thread, as in the Telegram bot, and talks to the page through a `WebScreen`.
Each open tab has a WebSocket: the screen's events go out on it, and answers come back.

    GET  /api/state      is a lesson running (here or elsewhere)? is today's lesson unfinished? are Anki and Ollama up?
    GET  /api/history    the last lessons' timing, part by part
    POST /api/ignore     {"day", "index", "key"}: leave a part's time out
    POST /api/lesson     {"flags": ["--restart", ...]}: start or continue today's lesson
    POST /api/stop       stop it, like :q
    WS   /ws             events out; {"type": "answer" | "here" | "gone" | "tutor" | "lookup" | "keep" | "stop" | "pause" | "resume" |
                         "dictation" | "slip", ...} in
"""
import argparse
import asyncio
import json
import subprocess
import sys
import threading
import traceback
from pathlib import Path
from urllib.parse import urlsplit

import lesson_guard
import resume
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.datastructures import Headers
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect
from telegram_chat import plain
from web_screen import WebScreen

ROOT = Path(__file__).resolve().parents[2]


def live_version(repo=ROOT):
    """The branch and short commit this server runs, read once at start, so the page can say what is live
    (e.g. while Bryan tests a feature branch). None outside a git checkout."""
    def git(*args):
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=5,
                              check=True).stdout.strip()
    try:
        return {"branch": git("rev-parse", "--abbrev-ref", "HEAD"), "commit": git("rev-parse", "--short", "HEAD"),
                "sha": git("rev-parse", "HEAD")}   # the full hash, for the page's link to the commit
    except (OSError, subprocess.SubprocessError):
        return None
LOGS = ROOT / "data" / "study_logs"
PROGRESS = ROOT / "data" / "progress.json"
DIST = ROOT / "web" / "dist"            # the built React app (npm run build in web/)
CONFIG = Path.home() / ".config" / "anki_mandarin" / "web.json"
PORT = 8770                             # 8765 is AnkiConnect's
IDENTITY = "tailscale-user-login"       # header names are case-insensitive; Starlette gives them in lower case
DONE = "🏁 The lesson has ended."
NOT_BUILT = """<!doctype html><meta charset="utf-8"><title>Lessons</title>
<p>The web app isn't built yet. Run <code>npm install</code> and <code>npm run build</code> in <code>web/</code>.</p>"""


def allowed_logins(path=CONFIG):
    """The Tailscale logins that may use the app (`{"allowed": ["you@github"]}`), or None for any tailnet login."""
    try:
        return set(json.loads(Path(path).read_text()).get("allowed") or []) or None
    except FileNotFoundError:
        return None


def same_origin(headers):
    """True if the page that sent this came from the app itself. Browsers send `Origin` with WebSockets
    and POSTs; another site open in the same browser would send its own."""
    origin = headers.get("origin")
    return origin is None or urlsplit(origin).netloc == headers.get("host")


class TailnetOnly:
    """Refuse requests that didn't come from your tailnet through `tailscale serve`, and WebSockets or
    POSTs sent by another site's page.

    Plain ASGI middleware, not Starlette's BaseHTTPMiddleware: that one only sees HTTP requests, so a
    WebSocket would get past it unchecked."""

    def __init__(self, app, allowed=None):
        self.app, self.allowed = app, allowed

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            headers = Headers(scope=scope)
            login = headers.get(IDENTITY)
            ok = login and (not self.allowed or login in self.allowed)
            if ok and (scope["type"] == "websocket" or scope.get("method") not in ("GET", "HEAD")):
                ok = same_origin(headers)
            if not ok:
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})   # 1008: policy violation
                else:
                    await PlainTextResponse("This app is private: open it from your tailnet.", status_code=403)(
                        scope, receive, send)
                return
        await self.app(scope, receive, send)


def history(logs=LOGS, days=14):
    """The last `days` days of lessons: each run with timing, part by part (minutes, breaks, left out)."""
    out = []
    for path in sorted(Path(logs).glob("*.json"), reverse=True)[:days]:
        for index, run in resume.runs_with_time(path):
            timing = run["timing"]
            seconds, away = timing.get("seconds", {}), timing.get("away_seconds", {})
            ignored = set(timing.get("ignored") or [])
            parts = [{"key": k, "emoji": e, "title": t, "minutes": round(seconds[k] / 60, 1),
                      "away": round(away.get(k, 0) / 60, 1), "ignored": k in ignored}
                     for k, e, t in resume.parts_of() if k in seconds]
            counted = sum(max(0, p["minutes"] - p["away"]) for p in parts if not p["ignored"] and p["key"] != "anki")
            out.append({"day": path.stem, "index": index, "started": run.get("started", ""),
                        "plan": timing.get("session_minutes"), "lesson_minutes": round(counted, 1),
                        "parts": parts})
    return out


def lesson_runner(argv, screen):
    import ai_lesson  # noqa: PLC0415 (heavy: only once a lesson starts)
    ai_lesson.main(argv, screen=lambda material, tutor: screen.attach(tutor, material), where="the browser")


def services():
    """Are Anki and Ollama up? The same checks as the bot."""
    from telegram_bot import anki_up, ollama_up  # noqa: PLC0415
    return {"anki": anki_up(), "ollama": ollama_up()}


class Lessons:
    """Starts lessons in a thread and keeps the screen every tab shares."""

    def __init__(self, screen=None, run=lesson_runner, check=None):
        from telegram_bot import ready  # noqa: PLC0415
        self.screen = screen or WebScreen()
        self.run, self.thread = run, None
        self.check = check or (lambda: ready(lambda text: self.screen.out(plain(text))))

    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, flags):
        if self.running():
            return "A lesson is already running here."
        elsewhere = lesson_guard.running()
        if elsewhere:
            return f"A lesson is already running in {elsewhere}."
        self.thread = threading.Thread(target=self._run, args=(list(flags),), daemon=True)
        self.thread.start()
        return None

    def _run(self, flags):
        self.screen.reset()
        end = DONE
        try:
            if not self.check():
                end = "⚠️ The lesson can't start yet."
            else:
                self.run(flags, self.screen)
                if self.screen.slept:
                    end = "▶️ Start the lesson again to continue from here."
        except SystemExit as e:  # the lesson's own "can't go on" messages, and a bad flag
            if e.code not in (None, 0):
                end = f"⚠️ The lesson stopped: {e.code}"
        except Exception as e:  # noqa: BLE001 (tell the page; the details go to the log)
            traceback.print_exc()
            end = f"⚠️ The lesson stopped with an error: {e!r}. The details are in the server's log."
        self.screen.ended(end)


class Built(StaticFiles):
    """The built page. Files under assets/ are named after their contents, so a browser may keep them; the
    rest (index.html, the icon, the manifest) are checked again on each visit, so a phone shows the new
    page right after `make web`, not one it kept."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code == 200 or response.status_code == 304:
            hashed = path.replace("\\", "/").startswith("assets/")
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if hashed else "no-cache"
        return response


def build_app(lessons=None, logs=LOGS, progress=PROGRESS, dist=DIST, dev=False, allowed=None, version=None):
    lessons = lessons or Lessons()
    version = version if version is not None else live_version()
    screen = lessons.screen

    async def state(request):
        status = await asyncio.to_thread(services)       # blocking HTTP calls: off the event loop
        here = lessons.running()
        return JSONResponse({"running": "the browser" if here else lesson_guard.running(), "here": here,
                             "unfinished": resume.unfinished(logs, progress), **status, "version": version})

    async def get_history(request):
        return JSONResponse(await asyncio.to_thread(history, logs))

    async def ignore(request):
        body = await request.json()
        try:
            resume.mark_ignored(logs, body["day"], int(body["index"]), body["key"])
        except (KeyError, IndexError, ValueError, FileNotFoundError) as e:
            return JSONResponse({"error": f"Can't change that part: {e!r}"}, status_code=400)
        return JSONResponse({"ok": True})

    async def lesson(request):
        body = await request.json() if await request.body() else {}
        flags = [str(f) for f in body.get("flags", [])]
        problem = lessons.start(flags)
        return JSONResponse({"error": problem} if problem else {"ok": True}, status_code=409 if problem else 200)

    async def stop(request):
        if not lessons.running():
            return JSONResponse({"error": "No lesson is running."}, status_code=409)
        screen.stop()
        return JSONResponse({"ok": True})

    async def socket(websocket: WebSocket):
        await websocket.accept()
        loop, outbox = asyncio.get_running_loop(), asyncio.Queue()

        def listener(event):        # called from the lesson's thread: hand the event to this loop
            loop.call_soon_threadsafe(outbox.put_nowait, event)

        for event in screen.listen(listener):
            outbox.put_nowait(event)
        # The end of the replay: the page swaps in what it rebuilt, and sets its clocks by the server's time.
        outbox.put_nowait({"type": "replayed", "now": screen.clock()})

        async def send():
            while True:
                await websocket.send_json(await outbox.get())

        sender = asyncio.create_task(send())
        try:
            while True:
                message = await websocket.receive_json()
                kind = message.get("type")
                if kind == "answer":
                    if not screen.answer(message.get("id"), str(message.get("text", ""))):
                        await websocket.send_json({"type": "late", "id": message.get("id")})
                elif kind == "here":
                    screen.here()
                elif kind == "gone":
                    screen.gone()
                elif kind == "stop":
                    screen.stop()
                elif kind == "pause":
                    ago = message.get("ago")
                    screen.pause(bool(message.get("auto")), ago if isinstance(ago, (int, float)) else 0)
                elif kind == "resume":
                    screen.resume()
                elif kind == "tutor" and message.get("question"):
                    asyncio.get_running_loop().run_in_executor(None, screen.ask_tutor, str(message["question"]))
                elif kind == "lookup" and message.get("text"):
                    asyncio.get_running_loop().run_in_executor(None, screen.look_up, str(message["text"]))
                elif kind == "dictation" and message.get("text"):
                    asyncio.get_running_loop().run_in_executor(None, screen.check_dictation, str(message["text"]),
                                                               bool(message.get("answer")))
                elif kind == "slip" and message.get("typed") and message.get("picked"):
                    screen.slip(message["typed"], message["picked"])
                elif kind == "keep" and message.get("word"):
                    asyncio.get_running_loop().run_in_executor(None, screen.keep, str(message["word"]), bool(message.get("keep")))
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            screen.forget(listener)
            sender.cancel()

    routes = [Route("/api/state", state), Route("/api/history", get_history),
              Route("/api/ignore", ignore, methods=["POST"]), Route("/api/lesson", lesson, methods=["POST"]),
              Route("/api/stop", stop, methods=["POST"]), WebSocketRoute("/ws", socket)]
    if Path(dist).is_dir():
        routes.append(Mount("/", Built(directory=dist, html=True)))
    else:
        routes.append(Route("/", lambda request: HTMLResponse(NOT_BUILT)))
    middleware = [] if dev else [Middleware(TailnetOnly, allowed=allowed)]
    return Starlette(routes=routes, middleware=middleware)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Daily lessons in the browser")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--dev", action="store_true", help="no Tailscale check (only for working on the app)")
    args = parser.parse_args(argv)
    import uvicorn  # noqa: PLC0415
    app = build_app(dev=args.dev, allowed=allowed_logins())
    print(f"Lessons on http://127.0.0.1:{args.port}" + (" (dev: no Tailscale check)" if args.dev else ""), file=sys.stderr)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
