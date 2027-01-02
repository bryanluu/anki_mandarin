"""Tests for web_server: the API and the WebSocket, with Starlette's test client. No Anki, no Ollama:
the lesson is a stand-in that asks one question through the same WebScreen."""
import datetime
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
import lesson_guard  # noqa: E402
import web_server as srv  # noqa: E402
from prompts import STOP, Prompt  # noqa: E402
import warnings  # noqa: E402

warnings.filterwarnings("ignore", message=".*httpx.*")   # the test client still works with httpx
from starlette.testclient import TestClient  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402

lesson_guard.LOCK = Path(tempfile.mkdtemp()) / "lesson.lock"   # never the real one: a lesson may be running

ME = {"Tailscale-User-Login": "me@github"}
QUESTION = Prompt("\n   ▶ ", "你好 means?", [("Enter", "skip"), STOP])


def stand_in(flags, screen):
    """A one-question lesson, as ai_lesson.main would run it."""
    screen.attach(None)
    screen.section("reading")
    screen.out("你好！")
    answer = screen.inp(QUESTION)
    screen.out(f"You said {answer} ({' '.join(flags)})")


def client(logs, lessons=None, **kw):
    lessons = lessons or srv.Lessons(run=stand_in, check=lambda: True)
    return TestClient(srv.build_app(lessons, logs=logs, dist=Path(logs) / "no-build", **kw)), lessons


def until(check):
    for _ in range(300):
        if check():
            return
        time.sleep(0.01)
    raise AssertionError("waited too long")


def test_only_your_tailnet_gets_in():
    with tempfile.TemporaryDirectory() as d:
        app, _ = client(d, allowed={"me@github"})
        assert app.get("/api/history").status_code == 403                                   # no Tailscale login
        assert app.get("/api/history", headers={"Tailscale-User-Login": "them@github"}).status_code == 403
        assert app.get("/api/history", headers=ME).status_code == 200
        assert "isn't built" in app.get("/", headers=ME).text
        other_site = {**ME, "Origin": "https://evil.example"}
        assert app.post("/api/stop", headers=other_site).status_code == 403                 # another site's page
        try:
            with app.websocket_connect("/ws"):                                              # no login
                raise AssertionError("connected")
        except WebSocketDisconnect as e:
            assert e.code == 1008
        try:
            with app.websocket_connect("/ws", headers=other_site):
                raise AssertionError("connected")
        except WebSocketDisconnect as e:
            assert e.code == 1008
        dev, _ = client(d, dev=True)
        assert dev.get("/api/history").status_code == 200                                   # --dev: no check


def test_history_and_leaving_a_part_out():
    run = {"started": "2026-12-23T14:17:40", "timing": {"seconds": {"reading": 900, "practice": 660, "anki": 4140},
                                                        "away_seconds": {"practice": 60}, "session_minutes": 55}}
    with tempfile.TemporaryDirectory() as d:
        Path(d, "2026-12-23.json").write_text(json.dumps({"runs": [run]}))
        app, _ = client(d)
        (day,) = app.get("/api/history", headers=ME).json()
        assert day["day"] == "2026-12-23" and day["lesson_minutes"] == 25.0 and day["plan"] == 55
        assert [p["key"] for p in day["parts"]] == ["reading", "practice", "anki"]
        assert app.post("/api/ignore", headers=ME, json={"day": "2026-12-23", "index": 0, "key": "reading"}).json() == {"ok": True}
        (day,) = app.get("/api/history", headers=ME).json()
        assert day["parts"][0]["ignored"] and day["lesson_minutes"] == 10.0
        assert app.post("/api/ignore", headers=ME, json={"day": "2026-12-01", "index": 0, "key": "x"}).status_code == 400


def test_a_lesson_over_the_websocket_with_a_late_second_tab():
    with tempfile.TemporaryDirectory() as d:
        saved, lesson_guard.LOCK = lesson_guard.LOCK, Path(d) / "lesson.lock"
        try:
            app, lessons = client(d)
            with app.websocket_connect("/ws", headers=ME) as tab:
                assert tab.receive_json()["type"] == "replayed"                             # nothing to replay yet
                assert app.post("/api/lesson", headers=ME, json={"flags": ["--restart"]}).json() == {"ok": True}
                seen = []
                while not seen or seen[-1]["type"] != "prompt":
                    seen.append(tab.receive_json())
                assert [e["type"] for e in seen] == ["started", "section", "line", "prompt"]
                assert app.post("/api/lesson", headers=ME, json={}).status_code == 409      # one at a time
                with app.websocket_connect("/ws", headers=ME) as late:                      # gets the lesson so far
                    replay = [late.receive_json() for _ in range(5)]
                    assert [e["type"] for e in replay] == ["started", "section", "line", "prompt", "replayed"]
                    assert abs(replay[-1]["now"] - time.time()) < 5                         # the server's time, for the clocks
                prompt = seen[-1]
                tab.send_json({"type": "answer", "id": prompt["id"], "text": "hello"})
                tab.send_json({"type": "answer", "id": prompt["id"], "text": "again"})       # too late
                rest = []
                while not {"late", "ended"} <= {e["type"] for e in rest}:    # in either order
                    rest.append(tab.receive_json())
                assert next(e for e in rest if e["type"] == "ended")["text"] == srv.DONE
                said = ["".join(t for _, t in e["spans"]) for e in rest if e["type"] == "line"]
                assert "You said hello (--restart)" in said
            until(lambda: not lessons.running())
            assert app.post("/api/stop", headers=ME).status_code == 409
        finally:
            lesson_guard.LOCK = saved


def test_selected_text_is_looked_up_over_the_websocket():
    with tempfile.TemporaryDirectory() as d:
        app, _ = client(d)
        with app.websocket_connect("/ws", headers=ME) as tab:
            assert tab.receive_json()["type"] == "replayed"
            tab.send_json({"type": "lookup", "text": "出行"})
            event = tab.receive_json()
            assert event["type"] == "lookup" and event["text"] == "出行"
            assert event["result"]["note"] == "Look-up works during a lesson."        # no lesson running


def test_stop_and_a_lesson_elsewhere():
    with tempfile.TemporaryDirectory() as d:
        saved, lesson_guard.LOCK = lesson_guard.LOCK, Path(d) / "lesson.lock"
        try:
            app, lessons = client(d)
            with lesson_guard.only_lesson("Telegram"):
                answer = app.post("/api/lesson", headers=ME, json={})
                assert answer.status_code == 409 and "Telegram" in answer.json()["error"]
            app.post("/api/lesson", headers=ME, json={})
            until(lambda: lessons.screen.asking not in (None, -1))
            assert app.post("/api/stop", headers=ME).json() == {"ok": True}
            until(lambda: not lessons.running())
            said = ["".join(t for _, t in e["spans"]) for e in lessons.screen.events if e["type"] == "line"]
            assert "You said :q ()" in said
        finally:
            lesson_guard.LOCK = saved


def test_the_page_is_checked_again_and_its_assets_are_kept():
    with tempfile.TemporaryDirectory() as d:
        dist = Path(d) / "dist"
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text("<!doctype html><title>t</title>", encoding="utf-8")
        (dist / "assets" / "index-abc123.js").write_text("1", encoding="utf-8")
        web = TestClient(srv.build_app(srv.Lessons(run=stand_in, check=lambda: True), logs=d, dist=dist, dev=True))
        page, asset = web.get("/"), web.get("/assets/index-abc123.js")
        assert page.status_code == 200 and page.headers["cache-control"] == "no-cache"
        assert asset.status_code == 200 and "immutable" in asset.headers["cache-control"]


def test_a_failed_check_says_so():
    with tempfile.TemporaryDirectory() as d:
        lessons = srv.Lessons(run=stand_in, check=lambda: False)
        app, _ = client(d, lessons)
        app.post("/api/lesson", headers=ME, json={})
        until(lambda: not lessons.running())
        assert lessons.screen.events[-1]["text"].startswith("⚠️ The lesson can't start")


def test_dictation_checks_and_fixed_slips_over_the_websocket():
    with tempfile.TemporaryDirectory() as d:
        app, lessons = client(d)
        with app.websocket_connect("/ws", headers=ME) as tab:
            assert tab.receive_json()["type"] == "replayed"
            tab.send_json({"type": "dictation", "text": "他门是学生", "answer": False})
            event = tab.receive_json()
            assert event["type"] == "dictation" and event["text"] == "他门是学生"
            assert [s["typed"] for s in event["slips"]] == ["门"]               # against the word list
            tab.send_json({"type": "slip", "typed": "门", "picked": "们"})
            tab.send_json({"type": "dictation", "text": "好", "answer": False})  # in order: the slip is in by now
            tab.receive_json()
        assert lessons.screen.slips[-1]["typed"] == "门" and lessons.screen.slips[-1]["picked"] == "们"


def test_the_state_says_which_branch_and_commit_are_live():
    import subprocess
    with tempfile.TemporaryDirectory() as d:
        repo = Path(d) / "repo"
        git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)  # noqa: E731
        repo.mkdir()
        git("init", "-q", "-b", "feature/AM-1_x")
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x")
        got = srv.live_version(repo)
        assert got["branch"] == "feature/AM-1_x" and len(got["commit"]) >= 7 and len(got["sha"]) == 40
        assert got["sha"].startswith(got["commit"])
        assert srv.live_version(Path(d) / "not-a-repo") is None
        before, srv.services = srv.services, lambda: {"anki": True, "ollama": True}
        try:
            app, _ = client(d, dev=True, version={"branch": "main", "commit": "abc1234", "sha": "abc1234" + "0" * 33})
            assert app.get("/api/state").json()["version"]["branch"] == "main"
        finally:
            srv.services = before


def test_the_state_says_whether_today_s_lesson_is_unfinished():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        logs, progress = d / "logs", d / "progress.json"
        logs.mkdir()
        (logs / f"{datetime.date.today().isoformat()}.json").write_text(json.dumps({"runs": [{"sections": ["4A-L01-T1"]}]}))
        saved, srv.services = srv.services, lambda: {"anki": True, "ollama": True}
        try:
            app, _ = client(logs, dev=True, progress=progress)
            assert app.get("/api/state").json()["unfinished"] is True               # begun, not done: "Continue lesson"
            progress.write_text(json.dumps({"completed": ["4A-L01-T1"]}))
            assert app.get("/api/state").json()["unfinished"] is False             # done: "Start lesson"
        finally:
            srv.services = saved


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for name, fn in tests:
        fn()
    print(f"{len(tests)} passed")
