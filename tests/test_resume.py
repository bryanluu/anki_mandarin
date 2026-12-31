"""Offline tests for continuing an unfinished lesson. Run: python tests/test_resume.py"""
import contextlib
import io
import itertools
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai_lesson as a  # noqa: E402
import resume as r  # noqa: E402
import test_lesson_flow as tf  # noqa: E402
import test_warmup as tw  # noqa: E402
import lesson_guard  # noqa: E402

lesson_guard.LOCK = Path(tempfile.mkdtemp()) / "lesson.lock"   # never the real one: a lesson may be running

TEXTS = ["4A-L01-T1"]
DAY = "2026-12-18"
STARTED = itertools.count()


def place(folder, date=DAY, completed=(), saved=None, sections=TEXTS):
    return r.find_place(folder, sections, set(completed), date, lambda day: saved, out=lambda *_: None)


def lesson(folder, answers, date=DAY, **kw):
    """Run the test lesson, logging to folder/date.json, from where the logs say it stopped."""
    here = kw.pop("place") if "place" in kw else place(folder, date)
    day, text, ex = tf.setup(folder / "cache")
    feed, lines, prompts, done = iter(answers), [], [], []

    def inp(prompt=""):
        prompts.append(prompt)
        return next(feed, "")
    tf.f.new_run = lambda: {"started": f"run {next(STARTED)}", "items": [], "finished": False}  # runs are kept by start time
    run = tf.f.run_lesson(day, 9, date, text, tf.cards(), ex, anki=tf.ta.FakeAnki(), deck_words=lambda: [], mark_done=done.extend,
                          log_path=folder / f"{date}.json", llm=None, inp=inp, out=lines.append, clock=tf.Clock(), place=here, **kw)
    return run, "\n".join(map(str, lines)), prompts, done


def folder():
    return tempfile.TemporaryDirectory()


def test_unfinished_is_what_the_home_button_reads():
    with folder() as d:
        d = Path(d)
        progress = d / "progress.json"
        assert not r.unfinished(d, progress)                       # no lesson yet: "Start lesson"
        (d / f"{DAY}.json").write_text(json.dumps({"runs": [{"sections": TEXTS}]}))
        assert r.unfinished(d, progress)                             # begun, not done: "Continue lesson"
        progress.write_text(json.dumps({"completed": TEXTS}))
        assert not r.unfinished(d, progress)                           # done: the button starts the next lesson


def test_an_unfinished_lesson_from_yesterday_is_unfinished_with_no_log_today():
    import datetime
    with folder() as d:
        d = Path(d)
        progress = d / "progress.json"
        yesterday = datetime.date.today() - datetime.timedelta(days=1)
        (d / f"{yesterday}.json").write_text(json.dumps({"runs": [{"sections": TEXTS}]}))
        assert r.unfinished(d, progress)                                  # today has no log: the lesson will in fact continue


def test_every_stop_continues_at_the_right_place_until_the_lesson_is_done():
    with folder() as d:
        d = Path(d)
        (d / "cache").mkdir()
        whole = lesson(d, [""] * 60, place=r.Place("x"), date="2026-12-01")[0]
        (d / "2026-12-01.json").unlink()
        asked, texts_shown = [], 0
        for n in range(1, 40):  # each run gets one step further, then stops
            run, out, prompts, done = lesson(d, ["", "", ":q", "n"])
            asked += [r.question_key(i["item"]) for i in run["items"]]
            texts_shown += out.count("📖  Reading 1/1")
            if run["finished"]:
                break
        assert run["finished"] and done == TEXTS and n > 5
        assert sorted(asked) == sorted(r.question_key(i["item"]) for i in whole["items"])  # each question once
        assert texts_shown <= 3


def test_second_run_skips_what_was_passed_and_says_so():
    with folder() as d:
        d = Path(d)
        lesson(d, ["", "A", "B", "", "", "", ":q", "n"])  # intro, two questions, the text, two words, stop at the third
        here = place(d)
        assert {"reading:4A-L01-T1"} <= here.passed and sum(s.startswith("words:") for s in here.passed) == 2
        run, out, prompts, done = lesson(d, [""] * 60)
        assert "Continuing the lesson you began earlier today. Done: Reading. Questions answered: 2." in out
        assert "Reading 1/1 was done earlier" in out and "🆕 1/4" not in out and "🆕 3/4" in out and "🆕 4/4" in out
        assert all(i["kind"] != "mcq" for i in run["items"]) and "Whole lesson, with the earlier part" in out
        assert done == TEXTS and run["timing"]["plan_minutes"]["reading"] == 0


def test_a_later_day_uses_the_material_and_place_of_the_first():
    with folder() as d:
        d = Path(d)
        lesson(d, ["", "A", "B", "", ":q", "n"])
        here = place(d, "2026-12-20")
        assert here.lesson_date == DAY and here.minutes == 0 and place(d).minutes > 0
        run, out, *_ = lesson(d, [":q", "n"], date="2026-12-20")
        assert f"you began on {DAY}" in out and run["lesson_date"] == DAY
        assert place(d, "2026-12-21").lesson_date == DAY


def test_the_question_on_a_new_day():
    with folder() as d:
        d = Path(d)
        lesson(d, ["", "A", "B", "", "", ":q", "n"])
        here = place(d, "2026-12-20")
        assert here.last_day == DAY
        for replies, how in (([""], "continue"), (["r"], "redo"), (["what", "REDO"], "redo"), ([":q"], "stop")):
            feed, lines = iter(replies), []
            assert r.ask_how(here, tf.te.day(), lambda p: next(feed), lines.append) == how
        assert f"lesson from {DAY} is still in progress" in lines[0]
        assert "Reading 1 of 1 · New words 1 of 4 · Questions answered: 2" in lines[2]
        lesson(d, [":q", "n"], date="2026-12-20")  # continued and stopped again: no question later that day
        assert place(d, "2026-12-20").last_day == "2026-12-20" and place(d, "2026-12-20").lesson_date == DAY


def program(d, date, typed, *flags):
    """ai_lesson.py itself in plain mode, with Qwen, Anki and the lesson replaced.
    Returns (arguments of run_lesson or None, {part: was it written anew}, output)."""
    got, anew = {}, {}

    def builder(name, result):
        def build(*args, regenerate=False, **kw):
            anew[name] = regenerate
            got.setdefault("caches", set()).update(Path(x).name for x in args if isinstance(x, Path))
            return result
        return build

    def run_lesson(*args, **kw):
        got.update(kw)
    sections = [a.Section("4A-L01-T1", 1, 1, "", "", {}, tf.WORDS)]
    fakes = {"LESSONS_DIR": d / "lessons", "STUDY_LOGS_DIR": d, "NAMES_FILE": d / "names", "load_progress": set, "require_ollama": lambda: None,
             "load_sources": lambda: sections, "deck_words": lambda: [], "run_lesson": run_lesson, "input": lambda p="": typed,
             "build_lesson_text": builder("text", {"items": [], "failed": {}}), "build_cards": builder("cards", ({}, {})),
             "build_exercises": builder("exercises", {"items": []})}
    old, argv, out = {k: getattr(a, k, None) for k in fakes}, sys.argv, io.StringIO()
    sys.argv = ["ai_lesson.py", "--plain", "--no-warmup", "--date", date, *flags]
    try:
        for k, v in fakes.items():
            setattr(a, k, v)
        with contextlib.redirect_stdout(out):
            a.main()
    finally:
        sys.argv = argv
        for k, v in old.items():
            setattr(a, k, v) if v is not None else delattr(a, k)
    return (got if "place" in got else None), anew, out.getvalue()


def test_the_program_asks_only_on_a_new_day_and_redo_writes_it_anew():
    with folder() as d:
        d = Path(d)
        lesson(d, ["", "A", "B", "", ":q", "n"])
        got, anew, out = program(d, DAY, "r")  # the same day: no question, so the r is never read
        assert "still in progress" not in out and got["place"].has("reading:4A-L01-T1") and not any(anew.values())
        got, anew, out = program(d, "2026-12-20", "")
        assert "still in progress" in out and got["place"].lesson_date == DAY and not got["restarted"]
        assert got["caches"] == {f"{DAY}.json"} and not any(anew.values())
        got, anew, out = program(d, "2026-12-20", "r")
        assert got["place"].lesson_date == "2026-12-20" and not got["place"] and got["restarted"]
        assert got["caches"] == {"2026-12-20.json"} and len(anew) == 3 and all(anew.values())
        assert program(d, "2026-12-20", ":q")[0] is None and program(d, "2026-12-20", ":q")[1] == {}
        got, anew, out = program(d, "2026-12-20", "", "--restart")
        assert "still in progress" not in out and got["restarted"] and got["caches"] == {f"{DAY}.json"} and not any(anew.values())


def test_done_other_and_future_lessons_are_not_continued():
    with folder() as d:
        d = Path(d)
        lesson(d, ["", "A", "B", "", ":q", "n"])
        assert place(d)
        assert not place(d, completed=TEXTS) and not place(d, sections=["4A-L01-T1", "4A-L01-T2"]) and not place(d, "2026-12-17")


def test_restart_forgets_the_place_for_good():
    with folder() as d:
        d = Path(d)
        lesson(d, ["", "A", "B", "", ":q", "n"])
        run, out, *_ = lesson(d, ["", "A", ":q", "n"], place=r.Place(DAY), restarted=True)
        assert "Continuing" not in out and [i["kind"] for i in run["items"]] == ["mcq"]
        assert not place(d).passed and len(place(d).records) == 1


def test_steps_are_logged_even_before_any_answer():
    with folder() as d:
        d = Path(d)
        here = r.Place("2026-12-10")  # begun, nothing passed yet: its date must survive
        run, *_ = lesson(d, ["", "", "", "", ":q", "n"], place=here)
        saved = json.loads((d / f"{DAY}.json").read_text(encoding="utf-8"))["runs"][0]
        assert saved["lesson_date"] == "2026-12-10" and saved["passed"] == ["reading:4A-L01-T1"] == run["passed"]


def test_runs_from_before_steps_were_logged():
    old = {"started": "x", "finished": False, "timing": {"seconds": {"intro": 60, "reading": 120, "words": 5, "practice": 60}},
           "items": [tw.rec(tw.MCQ, True), tw.rec(tw.TR, warmup="abc")]}
    with folder() as d:
        Path(d, f"{DAY}.json").write_text(json.dumps({"date": DAY, "runs": [old]}))
        here = place(d, saved=TEXTS)
        assert here.passed == {"reading", "words"} and here.has("words:材料") and not here.has("grammar")
        assert len(here.records) == 1 and round(here.minutes, 2) == 4.08  # the warm-up answer is not part of the lesson
        assert here.left([tw.MCQ, tw.TR]) == [tw.TR]
        assert not place(d, saved=None) and not place(d, saved=["other"])


def test_breaks_and_ignored_runs_do_not_use_up_the_days_time():
    run = {"started": "x", "finished": False, "sections": TEXTS, "lesson_date": DAY, "passed": [],
           "timing": {"seconds": {"intro": 60, "practice": 46 * 60, "anki": 600}, "away_seconds": {"practice": 40 * 60}}}
    ignored = {**run, "timing": {"seconds": {"warmup": 600}, "ignore": True}}
    with folder() as d:
        Path(d, f"{DAY}.json").write_text(json.dumps({"date": DAY, "runs": [run, ignored]}))
        assert round(place(d).minutes) == 7   # 1 + 46 - 40; the Anki review and the ignored run count nothing
    run["timing"]["ignored"] = ["intro"]
    with folder() as d:
        Path(d, f"{DAY}.json").write_text(json.dumps({"date": DAY, "runs": [run]}))
        assert round(place(d).minutes) == 6   # the intro is not counted either


def test_parts_of_the_last_lesson_can_be_left_out_afterwards():
    finished = {"timing": {"seconds": {"reading": 900, "practice": 660, "anki": 4140}}}
    with folder() as d:
        d = Path(d)
        out = []
        assert r.ignore_parts(d, lambda p="": "", out.append) == [] and "no lesson" in out[-1]
        (d / "2026-12-22.json").write_text(json.dumps({"runs": [{"timing": {"seconds": {"intro": 60}}}]}))
        (d / "2026-12-23.json").write_text(json.dumps({"runs": [finished, {"items": []}]}))   # the last run with timing
        asked = []
        assert r.ignore_parts(d, lambda p="": asked.append(p) or "3", out.append) == ["anki"]
        assert "3. 🗂️ Anki review (69 min)" in "\n".join(out) and "Anki review on 2026-12-23 won't count" in out[-1]
        saved = json.loads((d / "2026-12-23.json").read_text())["runs"][0]["timing"]
        assert saved["ignored"] == ["anki"] and saved["seconds"]["anki"] == 4140             # the time is kept
        assert r.ignore_parts(d, out=out.append, part="Reading") == ["reading"]              # by title or key
        assert r.ignore_parts(d, out=out.append, part="anki") == [] and "No part called" in out[-1]
        assert r.ignore_parts(d, lambda p="": "", out.append) == []                          # Enter: none
        r.ignore_parts(d, lambda p="": "1", out.append)
        assert r.ignore_parts(d, lambda p="": "1", out.append) == ["intro"]   # the day before: the most recent with time
        assert r.ignore_parts(d, lambda p="": "1", out.append) == [] and "no lesson" in out[-1]


def test_an_older_lesson_and_its_runs_can_be_picked_by_date():
    runs = [{"started": "2026-12-20T10:26:44", "timing": {"seconds": {"warmup": 600}}},
            {"started": "2026-12-20T11:00:00", "timing": {"seconds": {"reading": 6720}, "ignore": True}},   # left out whole
            {"started": "2026-12-20T14:17:40", "timing": {"seconds": {"reading": 900, "anki": 4140}}}]
    with folder() as d:
        d = Path(d)
        (d / "2026-12-20.json").write_text(json.dumps({"runs": runs}))
        (d / "2026-12-23.json").write_text(json.dumps({"runs": [{"timing": {"seconds": {"anki": 600}}}]}))
        out = []
        assert r.ignore_parts(d, lambda p="": "3", out.append, day="2026-12-20") == ["anki"]
        listed = "\n".join(out)
        assert "1. 🔥 Warm-up (10 min) (run at 10:26)" in listed and "3. 🗂️ Anki review (69 min) (run at 14:17)" in listed
        assert "112 min" not in listed                                     # the run left out whole is not offered
        assert json.loads((d / "2026-12-20.json").read_text())["runs"][2]["timing"]["ignored"] == ["anki"]
        assert r.ignore_parts(d, out=out.append, part="reading", day="2026-12-20") == ["reading"]
        assert r.ignore_parts(d, out=out.append, day="2026-12-01") == [] and "Nothing to change in the lesson of 2026-12-01" in out[-1]


def test_ai_lesson_ignore_changes_only_the_log():
    saved = a.STUDY_LOGS_DIR
    with folder() as d:
        Path(d, "2026-12-23.json").write_text(json.dumps({"runs": [{"timing": {"seconds": {"anki": 600}}}]}))
        a.STUDY_LOGS_DIR = Path(d)
        try:
            with contextlib.redirect_stdout(io.StringIO()) as printed:
                a.main(["--ignore", "anki", "2026-12-23"])
        finally:
            a.STUDY_LOGS_DIR = saved
        assert "won't count" in printed.getvalue()
        assert json.loads(Path(d, "2026-12-23.json").read_text())["runs"][0]["timing"]["ignored"] == ["anki"]


def test_the_app_shows_passed_sections_for_looking_back_without_asking():
    class Screen:
        stopping = False
        seen = []

        def plan(self, *_):
            pass

        def section(self, key):
            self.seen.append(key)
    with folder() as d:
        d = Path(d)
        here = r.Place(DAY, {"reading", "words", "grammar"})
        run, out, prompts, _ = lesson(d, [""] * 60, place=here, screen=Screen())
    assert "📖  Reading 1/1   4A-L01-T1 · done earlier" in out and "💬 English" in out and "🆕 4/4" in out
    assert all(i["kind"] != "mcq" for i in run["items"]) and not any("next word" in p for p in prompts)
    assert "reading" not in run["timing"]["seconds"] and "practice" in run["timing"]["seconds"]


if __name__ == "__main__":
    names = [n for n in list(globals()) if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} passed")
