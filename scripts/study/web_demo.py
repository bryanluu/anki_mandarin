"""A real lesson, run offline from a day's saved material, for looking at the web app without touching
anything: no Ollama, no Anki, no log or progress written outside a temporary folder.

    python scripts/study/web_demo.py --serve                 # the web app on http://127.0.0.1:8771, --dev
    python scripts/study/web_demo.py --record web/src/demo/lesson.json   # the Pages demo's recording

The lesson code is the real one (`lesson_flow.run_lesson`), with stand-ins around it:
- the day's text, grammar notes, exercises and cards come from data/lessons/DATE.json (a copy of it);
  anything not saved there raises instead of asking Qwen;
- answers count only when they match the expected answer exactly (the real app asks Qwen's judge);
- Anki is a stand-in that adds the cards to a dict.
"""
import argparse
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

import ai_lesson as ai
import names
from exercises import build_exercises
from grammar_notes import build_grammar_notes
from lesson_flow import run_lesson
from lesson_text import build_lesson_text

ROOT = Path(__file__).resolve().parents[2]
LESSONS = ROOT / "data" / "lessons"
DEMO_DATE = "2026-12-23"
NOT_QWEN = "The demo only takes the expected answer; the real app asks a local LLM (Qwen) to judge."


class Offline(Exception):
    """Something the saved material doesn't have, which would need Qwen."""


def refuse(*_args, **_kwargs):
    raise Offline("not in the saved material")


def exact_only(prompt, **_kwargs):
    """The judge's place: every answer that isn't an exact match is wrong, with a note why."""
    return {"reading": "", "verdict": "wrong", "reason": NOT_QWEN, "better": ""}


class StandInAnki:
    """Enough of AnkiConnect for a lesson's end: cards go into a dict, the deck is small and quiet."""

    def __init__(self):
        self.notes = {}

    def __call__(self, action, **p):
        if action == "addNote":
            nid = 100 + len(self.notes)
            note = p["note"]
            self.notes[nid] = {"fields": {f: {"value": v} for f, v in note["fields"].items()}, "tags": list(note["tags"])}
            return nid
        if action == "findNotes":
            return list(self.notes)
        if action == "notesInfo":
            return [self.notes[i] for i in p["notes"] if i in self.notes]
        if action == "getDeckStats":
            return {"1": {"new_count": 0, "learn_count": 0, "review_count": 40}}
        if action == "findCards":
            return [0] * (40 if "is:review" in p.get("query", "") else 0)
        if action == "deckNames":
            return ["Keats Mandarin"]
        if action == "getDeckConfig":
            return {"id": 1, "name": "Default", "new": {"perDay": 20}, "rev": {"perDay": 200}}
        if action in ("cardReviews", "cardsInfo"):
            return []
        return True   # addTags, setDueDate, saveDeckConfig, sync...


def offline_day(date, folder):
    """The day and its material, rebuilt from a copy of data/lessons/DATE.json in `folder`."""
    cache_path = Path(folder) / f"{date}.json"
    shutil.copy(LESSONS / f"{date}.json", cache_path)
    cache = json.loads(cache_path.read_text(encoding="utf-8"))
    by_id = {s.id: s for s in ai.load_sources()}
    sections = [by_id[i] for i in cache["sections"]]
    new = [w for s in sections for w in s.words if w["word"] in cache["cards"]]
    day = ai.Day(sections, new, [], [])
    quiet = lambda *_: None  # noqa: E731
    text = build_lesson_text(day, cache_path, date, refuse, out=quiet)
    notes = build_grammar_notes(day, cache_path, refuse, out=quiet)[0]
    exercises = build_exercises(day, text, cache_path, date, refuse, out=quiet)
    return day, text, notes, exercises, cache["cards"]


def offline_lesson(date=DEMO_DATE):
    """A lesson runner for web_server.Lessons: the real lesson on saved material, in a fresh temporary
    folder each time, so nothing outside it changes."""
    def run(_flags, screen):
        with tempfile.TemporaryDirectory() as folder:
            day, text, notes, exercises, cards = offline_day(date, folder)
            names.load(Path(folder), Path(folder) / "names.json")
            screen.attach(None)
            run_lesson(day, 0, date, text, cards, exercises, anki=StandInAnki(), deck_words=lambda: [],
                       mark_done=lambda ids: None, log_path=Path(folder) / "log.json", llm=exact_only,
                       inp=screen.inp, out=screen.out, screen=screen, grammar_notes=notes,
                       sync=False, offer_limits=False)
    return run


SKIPPED = re.compile(r"^\s*⏭️ Skipped\. Answer: (.+?)\s*$")
RESULT = re.compile(r"^\s*🎯 Result: ")
# The recording's own timing and sync notes: all zero, or about flags, so meaningless in the demo.
OFFLINE_ONLY = re.compile(r"^\s*(⏱️ The lesson took |⚠️ Sync skipped)")
TIME_TABLE = re.compile(r"^\s*⏱️ Time\s*$")


def text(event):
    return "".join(t for _, t in event.get("spans", []))


def recording(events):
    """The events of a lesson where every question was skipped, ready for the Pages demo:
    - a question gets `expected` from the "⏭️ Skipped. Answer: X" line after it (for A-D, the letter),
      and that line gets `feedback`: the demo shows it only if the visitor skips too;
    - the result block at the end gets `result`: the demo puts its own score there;
    - the recording's timing (all 0 min) and its sync note get `drop`;
    - `answered` events go: the demo makes its own from the visitor's answers."""
    out, asked, in_result, in_time = [], None, False, False
    for event in events:
        event = dict(event)
        if event["type"] == "answered":
            continue
        if event["type"] == "prompt":
            asked = event
        elif event["type"] == "line":
            line = text(event)
            found = SKIPPED.match(line)
            if found and asked is not None and "expected" not in asked:
                answer = found.group(1)
                asked["expected"] = answer.split(".", 1)[0] if asked.get("choices") and re.match(r"^[A-D]\. ", answer) else answer
                asked["skipped"] = len(out)          # the index of this line in the recording
                event["feedback"] = True
            elif RESULT.match(line):
                in_result = True
            elif TIME_TABLE.match(line):
                in_time = True
            if OFFLINE_ONLY.match(line):
                event["drop"] = True
            if in_time:
                if not line.strip():
                    in_time = False
                else:
                    event["drop"] = True
            if in_result:
                if not line.strip():
                    in_result = False
                else:
                    event["result"] = True
        out.append(event)
    return out


def record(date, path):
    """Run the lesson offline, skipping every question, and save its events for the Pages demo."""
    import threading  # noqa: PLC0415
    import time  # noqa: PLC0415

    import web_screen  # noqa: PLC0415
    screen, events = web_screen.WebScreen(), []
    screen.listen(events.append)
    done = threading.Event()

    def skip_all():
        while not done.is_set():
            if screen.asking not in (None, -1):
                screen.answer(screen.asking, "")
            time.sleep(0.002)
    threading.Thread(target=skip_all, daemon=True).start()
    try:
        offline_lesson(date)([], screen)
    finally:
        done.set()
    steps = recording(events)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps({"date": date, "events": steps}, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    questions = sum(1 for e in steps if e["type"] == "prompt" and "expected" in e)
    print(f"Saved {len(steps)} events, {questions} questions with an expected answer, to {path}", file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description="An offline lesson for the web app (no Ollama, no Anki)")
    parser.add_argument("--date", default=DEMO_DATE, help="the saved day to use (data/lessons/DATE.json)")
    parser.add_argument("--serve", action="store_true", help="run the web app on it, with no Tailscale check")
    parser.add_argument("--port", type=int, default=8771)
    parser.add_argument("--record", metavar="PATH", help="save the lesson's events for the Pages demo")
    args = parser.parse_args(argv)
    if args.record:
        record(args.date, args.record)
        return
    if args.serve:
        import uvicorn  # noqa: PLC0415
        import web_server  # noqa: PLC0415
        lessons = web_server.Lessons(run=offline_lesson(args.date), check=lambda: True)
        print(f"Offline lesson of {args.date} on http://127.0.0.1:{args.port}", file=sys.stderr)
        uvicorn.run(web_server.build_app(lessons, dev=True), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
