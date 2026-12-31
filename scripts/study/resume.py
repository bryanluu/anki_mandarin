"""Continue an unfinished lesson where it stopped: by itself on the same day, after asking on a later one.

There is no separate file for this: every run logs its texts, the day whose saved material it used
(`lesson_date`), the steps that were passed (`passed`) and each answer. Looking through the logs of
the same lesson gives the place to go on from.
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from exercises import expected_text
from prompts import STOP, Prompt
from warmup import load_logs

ORDER = ["reading", "words", "grammar", "practice"]


def question_key(item):
    return item["kind"], item.get("q") or item.get("text") or expected_text(item)


@dataclass
class Place:
    """How far a lesson got. Steps are "reading:4A-L02-T1", "words:房东" or "grammar"; a bare "reading"
    or "words" means all of it."""
    lesson_date: str
    passed: set = field(default_factory=set)
    records: list = field(default_factory=list)  # the answers given so far, without the warm-up
    minutes: float = 0.0                         # study time already spent on it today
    last_day: str = ""                           # when it was last worked on

    def __post_init__(self):
        self.save = lambda step: None  # run_lesson sets this, to log each step as it is passed

    def __bool__(self):
        return bool(self.passed or self.records)

    def has(self, step):
        return step in self.passed or step.split(":")[0] in self.passed

    def did(self, step):
        self.passed.add(step)
        self.save(step)

    def left(self, items):
        """The questions that were not asked yet."""
        answered = {question_key(r["item"]) for r in self.records}
        return [i for i in items if question_key(i) not in answered]


def passed_steps(run):
    """What a run passed. Runs from before this was logged show it in their timing: a section was passed
    if a later one was reached."""
    if "passed" in run:
        return set(run["passed"])
    reached = [k for k in ORDER if k in run.get("timing", {}).get("seconds", {})]
    return set(reached[:-1])


def describe(place, day):
    """How far the lesson got, such as "Reading 1 of 2 · New words 3 of 8 · Questions answered: 2"."""
    def count(title, steps):
        return f"{title} {sum(map(place.has, steps))} of {len(steps)}" if steps else ""
    parts = [count("Reading", [f"reading:{s.id}" for s in day.sections]),
             count("New words", [f"words:{w['word']}" for w in day.new_words]),
             "Grammar done" if place.has("grammar") else "", f"Questions answered: {len(place.records)}"]
    return " · ".join(p for p in parts if p)


def ask_how(place, day, inp, out):
    """A new day with an unfinished lesson. Returns "continue", "redo" (written anew) or "stop"."""
    out(f"\n🔁 Your lesson from {place.lesson_date} is still in progress.")
    out("   Texts: " + ", ".join(s.id for s in day.sections))
    out(f"   {describe(place, day)}")
    out("\n   Continue: go on where you stopped, with the same texts and questions.")
    out("   Redo: start over, and Qwen writes new texts and questions.")
    while True:
        try:
            reply = inp(Prompt("\n   ⏎ Press Enter to continue it, or r to redo it (:q stops) ", "Continue this lesson, or redo it?",
                               [("Enter", "continue"), ("r", "redo"), STOP])).strip().lower()
        except EOFError:
            return "stop"
        if reply in ("", "c", "continue", "r", "redo", ":q"):
            return {"r": "redo", "redo": "redo", ":q": "stop"}.get(reply, "continue")


def find_place(logs_dir, sections, completed, date, saved_sections, out=print):
    """The Place in the lesson with exactly these texts, or a new one if it was not begun, or was done.
    `saved_sections(day)` gives the texts in that day's saved material, for runs that did not log them."""
    place = Place(date)
    if all(s in completed for s in sections):
        return place
    runs = []
    for log in load_logs(logs_dir, date, out):
        for run in log["runs"]:
            lesson_date = run.get("lesson_date") or log["date"]
            if (run.get("sections") or saved_sections(lesson_date)) == sections:
                runs.append((log["date"], lesson_date, run))
    runs = [r for r in runs if r[1] == runs[-1][1]]  # the material last used
    for day, lesson_date, run in runs:
        if run.get("restarted"):
            place = Place(lesson_date)
        place.lesson_date, place.last_day = lesson_date, day
        place.passed |= passed_steps(run)
        place.records += [r for r in run.get("items", []) if r.get("item") and not r.get("warmup")]
        if day == date:
            timing = run.get("timing", {})
            if not timing.get("ignore"):  # a run marked by hand: its times are not study time
                away, ignored = timing.get("away_seconds") or {}, set(timing.get("ignored") or [])
                place.minutes += sum(max(0, v - away.get(k, 0)) for k, v in timing.get("seconds", {}).items()
                                     if k != "anki" and k not in ignored) / 60
    return place


# -- leaving a part of a finished lesson out of the timing (ai_lesson.py --ignore, the app's last screen, /ignore)
def parts_of():
    """(key, emoji, title) of each part of a lesson, in order."""
    from lesson_flow import PLAN  # noqa: PLC0415 (lesson_flow imports this module)
    return [(k, e, t) for k, e, t, _ in PLAN] + [("anki", "🗂️", "Anki review")]


DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def runs_with_time(path):
    """[(run index, run)] of a day's log that have timing and are not left out as a whole."""
    try:
        runs = json.loads(Path(path).read_text(encoding="utf-8")).get("runs", [])
    except (OSError, ValueError):
        return []
    return [(i, run) for i, run in enumerate(runs)
            if run.get("timing", {}).get("seconds") and not run["timing"].get("ignore")]


def unfinished(logs, progress):
    """Is the lesson still in progress: the most recent run that logged its texts — from the latest day's
    log that has one, any day — and those texts are not all completed yet (progress.json). The lesson a
    Continue resumes is not tied to a day (find_place reads every log), so this looks at every day, not
    only today's. The page's Home button reads it: "Continue lesson" or "Start lesson"."""
    try:
        done = set(json.loads(Path(progress).read_text(encoding="utf-8")).get("completed", []))
    except (OSError, ValueError):
        done = set()
    for path in sorted(Path(logs).glob("*.json"), reverse=True):
        try:
            runs = json.loads(path.read_text(encoding="utf-8")).get("runs", [])
        except (OSError, ValueError):
            continue
        for run in reversed(runs):
            if run.get("sections"):
                return not set(run["sections"]) <= done
    return False


def ignorable(logs, day=None):
    """(day, [(run index, started, key, emoji, title, minutes)]): the parts still counted in that day's
    runs, or in the most recent day that has any. (None, []) if there is none."""
    paths = [Path(logs) / f"{day}.json"] if day else sorted(Path(logs).glob("*.json"), reverse=True)
    for path in paths:
        parts = [(i, run.get("started", ""), *part) for i, run in runs_with_time(path) for part in countable(run)]
        if parts or day:
            return path.stem, parts
    return None, []


def countable(run):
    """The parts of a run that have time and are still counted: [(key, emoji, title, minutes)]."""
    timing = run.get("timing", {})
    seconds, ignored = timing.get("seconds", {}), set(timing.get("ignored") or [])
    return [(k, e, t, seconds[k] / 60) for k, e, t in parts_of() if k in seconds and k not in ignored]


def mark_ignored(logs, day, index, key):
    """Leave this part of that run out of the timing. Its time stays in the log."""
    from lesson_text import write_json  # noqa: PLC0415
    path = Path(logs) / f"{day}.json"
    log = json.loads(path.read_text(encoding="utf-8"))
    ignored = log["runs"][int(index)].setdefault("timing", {}).setdefault("ignored", [])
    if key not in ignored:
        ignored.append(key)
    write_json(path, log)


def ignore_parts(logs, inp=input, out=print, part=None, day=None):
    """Ask which parts of a lesson shouldn't count (or take `part`, a key or title), and mark them.
    `day` is the lesson's date (YYYY-MM-DD); without it, the most recent one."""
    day, parts = ignorable(logs, day)
    if not parts:
        out(f"Nothing to change in the lesson of {day}." if day else "There's no lesson to change yet.")
        return []
    several = len({i for i, *_ in parts}) > 1

    def when(started):
        return f" (run at {started[11:16]})" if several and len(started) >= 16 else ""
    if part:
        chosen = [p for p in parts if part.lower() in (p[2], p[4].lower())]
        if not chosen:
            out(f"No part called {part!r} is counted in the lesson of {day}: " + ", ".join(dict.fromkeys(p[2] for p in parts)))
            return []
    else:
        out(f"\n🚫 The lesson of {day}: which parts shouldn't count? Their time stays in the log.")
        for n, (i, started, k, e, t, minutes) in enumerate(parts, 1):
            out(f"   {n}. {e} {t} ({minutes:.0f} min){when(started)}")
        answer = inp(Prompt("   Numbers (e.g. 1 3), or Enter for none\n   ▶ ", "Which parts shouldn't count?",
                            [("1 3", "pick by number"), ("Enter", "none")]))
        chosen = [parts[int(n) - 1] for n in re.findall(r"\d+", answer) if 1 <= int(n) <= len(parts)]
    for i, started, k, e, t, _ in chosen:
        mark_ignored(logs, day, i, k)
        out(f"   🚫 {t} on {day}{when(started)} won't count.")
    return [k for _, _, k, *_ in chosen]
