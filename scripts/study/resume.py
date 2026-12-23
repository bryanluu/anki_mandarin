"""Continue an unfinished lesson where it stopped: by itself on the same day, after asking on a later one.

There is no separate file for this: every run logs its texts, the day whose saved material it used
(`lesson_date`), the steps that were passed (`passed`) and each answer. Looking through the logs of
the same lesson gives the place to go on from.
"""
from dataclasses import dataclass, field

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
