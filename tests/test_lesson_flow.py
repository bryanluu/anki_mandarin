"""Offline tests for lesson_flow.py with scripted input. Run: python tests/test_lesson_flow.py"""
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import exercises as e  # noqa: E402
import lesson_flow as f  # noqa: E402
import test_anki_inject as ta  # noqa: E402
import test_exercises as te  # noqa: E402

WORDS = te.WORDS


def cards():
    return {w["word"]: ta.card(w["word"], "cáiliào" if w["word"] == "材料" else "x", structure=None) for w in WORDS}


def setup(tmp, **kw):
    day = te.day()
    text = te.text_result()
    ex = e.build_exercises(day, text, Path(tmp) / "c.json", "2026-12-18", te.router(te.DEFAULT), out=lambda *_: None)
    return day, text, ex


class Clock:
    def __init__(self, step=60):
        self.t, self.step = 0.0, step

    def __call__(self):
        self.t += self.step
        return self.t


def run(tmp, answers, anki=None, **kw):
    day, text, ex = setup(tmp)
    feed = iter(answers)
    lines, prompts = [], []

    def inp(prompt=""):
        prompts.append(prompt)
        return next(feed, "")
    fake = anki or ta.FakeAnki(due=30, unseen=0, stats=(0, 0, 30))
    done = []
    params = dict(anki=fake, deck_words=lambda: [], mark_done=done.extend, log_path=Path(tmp) / "log.json", llm=te.router(judge={"correct": True, "reason": "ok"}),
                  inp=inp, out=lines.append, clock=Clock())
    params.update(kw)
    result = f.run_lesson(day, 100, "2026-12-18", text, cards(), ex, **params)
    return result, "\n".join(map(str, lines)), prompts, fake, done


def test_sections_come_in_order_with_pauses_and_anki_last():
    with tempfile.TemporaryDirectory() as d:
        _, out, prompts, fake, done = run(d, [""] * 60)
    marks = ["🎓  HSK 4 lesson", "📖  Reading 1/1", "🆕  New words", "✏️  Practice", "Adding 4 new cards",
             "🔄 Synced", "Time to start the day's Anki review"]
    pos = [out.index(x) for x in marks]
    assert pos == sorted(pos), pos
    assert sum("Press Enter" in p for p in prompts) >= 5
    assert done == ["4A-L01-T1"] and fake.calls[-1] == "sync"
    assert "⏲️ Set a timer for" in out and "Press Enter when you have finished the review" in "".join(prompts)


def test_word_cards_and_grammar_points_carry_their_data():
    with tempfile.TemporaryDirectory() as d:
        _, text, ex = setup(d)
        point = {"name": "既……又……", "pattern": "既A又B", "examples": ["这家饭馆既好吃又便宜。", "她既聪明又努力。"]}
        day = te.a.Day([te.a.Section(id="4A-L01-T1", lesson=1, text=1, text_type="dialogue", scene="s", grammar=point, words=WORDS)],
                       WORDS, [], [])
        lines = []
        f.run_lesson(day, 100, "2026-12-18", text, cards(), ex, anki=ta.FakeAnki(due=30, unseen=0, stats=(0, 0, 30)),
                     deck_words=lambda: [], mark_done=lambda *_: None, log_path=Path(d) / "log.json", llm=te.router(judge={"correct": True, "reason": "ok"}),
                     inp=lambda p="": "", out=lines.append, clock=Clock(), grammar_notes={
                         "4A-L01-T1": {"meaning": "Both … and …", "structure": "S + 既 + A，又 + B", "usage": ["Same subject."],
                                       "translations": ["One."], "pinyin": {}, "other_uses": ""}})
    data = [p.data for p in lines if getattr(p, "data", None)]
    words = [x["word"] for x in data if "word" in x]
    assert [w["word"] for w in words] == [w["word"] for w in day.new_words if w["word"] in cards()]
    first = words[0]
    assert first["n"] == 1 and first["total"] == len(words) and first["examples"][0].keys() == {"zh", "en"}
    assert first["meanings"][0].keys() == {"pos", "gloss"} and first["pinyin"]
    points = [x["grammar"] for x in data if "grammar" in x]
    assert points, "the test day has a grammar point"
    g = points[0]
    assert g["text"] == "4A-L01-T1" and g["meaning"] == "Both … and …" and g["usage"] == ["Same subject."]
    assert g["name"] == "既……又……" and g["pattern"] == "既A又B" and set(g["fragments"]) == {"既", "又"}
    assert g["examples"][0]["en"] == "One." and all(x["en"] == "" for x in g["examples"][1:])   # no translation: blank


def test_a_word_typed_at_a_pause_is_looked_up_and_the_pause_waits_again():
    feed, prompts, looked = iter(["?名词", "又向", "ok", ""]), [], []
    pacer = f.Pacer(inp=lambda p="": (prompts.append(p), next(feed))[1])
    pacer.lookup = lambda query, item: looked.append((query, item["section"]))
    pacer.wait("Press Enter for the next word", "4A-L01-T1")
    assert looked == [("名词", "4A-L01-T1"), ("又向", "4A-L01-T1")]
    assert len(prompts) == 3 and "↩️" in prompts[1] and ("?word", "look up") in prompts[0].actions
    f.Pacer(inp=lambda p="": "名词").wait()   # without a lookup, Chinese just continues


def test_lookups_work_while_reading_words_and_grammar():
    with tempfile.TemporaryDirectory() as d:
        result, out, prompts, fake, _ = run(d, ["", "", "", "", "?材料"] + [""] * 60)
    assert any("↩️" in p for p in prompts) and "   材料  cáiliào  noun" in out   # a lesson word: shown from the lesson


def test_reading_asks_questions_before_showing_english():
    with tempfile.TemporaryDirectory() as d:
        _, out, *_ = run(d, [""] * 60)
    assert out.index("🧠 1/2 · Comprehension") < out.index("💬 English") < out.index("🆕 1/4")


def test_grading_uses_the_requested_emojis():
    with tempfile.TemporaryDirectory() as d:
        day, text, ex = setup(d)
        first, second = [i for i in ex["items"] if i["kind"] == "mcq"]
        right, wrong = first["answer"], "D" if second["answer"] != "D" else "C"
        _, out, *_ = run(d, ["", right, wrong])  # intro Enter, then the two reading questions
    assert "✅ Correct" in out and "❌ Answer:" in out


def test_timing_is_recorded_and_anki_minutes_follow_the_lesson():
    with tempfile.TemporaryDirectory() as d:
        result, out, *_ = run(d, [""] * 60, clock=Clock(step=120), session_minutes=55)
        secs = result["timing"]["seconds"]
        assert set(secs) >= {"intro", "reading", "words", "practice", "anki"} and all(v > 0 for v in secs.values())
        saved = json.loads((Path(d) / "log.json").read_text(encoding="utf-8"))
        assert saved["runs"][0]["timing"]["session_minutes"] == 55
    lesson_min = sum(v for k, v in secs.items() if k != "anki") / 60
    assert f"so today's Anki review gets {max(10, min(40, round(55 - lesson_min)))} min" in out
    assert "⏱️ Time" in out and "(plan " in out


def test_a_long_wait_on_one_question_is_a_break_not_study_time():
    now = [0.0]
    waits = iter([60, 45 * 60, 30 * 60])  # an answer, a dog walk, then the Anki review itself

    def inp(prompt=""):
        now[0] += next(waits)
        return ""
    p = f.Pacer(inp=inp, clock=lambda: now[0])
    ask = p.timed(inp)
    p.start("practice")
    ask("Which?")
    ask("Which?")
    p.start("anki")
    ask("Press Enter when you have finished the review")
    p.stop()
    assert p.seconds["practice"] == 46 * 60 and p.away == {"practice": 35 * 60}   # the real time is kept
    assert p.counted("practice") == 11 * 60 and p.lesson_minutes() == 11           # planning leaves the break out
    assert p.seconds["anki"] == 30 * 60 and "anki" not in p.away                  # the review keeps its time
    lines = []
    f.timing_table(p, {k: 5 for k in ("intro", "warmup", "reading", "words", "grammar", "practice", "anki")}, lines.append)
    assert "   ✏️ Practice: 46 min (⏸️ 35 away, plan 5, +6)" in lines and "   Total: 41 min (plan 10)" in lines
    p.seconds, p.away, lines = {"practice": 120}, {"practice": 30}, []
    f.timing_table(p, {"practice": 5}, lines.append)
    assert not any("away" in line.lower() or "Breaks" in line for line in lines)   # under a minute: no note


def test_breaks_are_logged_and_shown():
    with tempfile.TemporaryDirectory() as d:
        clock = Clock(step=20 * 60)                     # every step looks like a 20-minute break
        result, out, *_ = run(d, [""] * 60, clock=clock, session_minutes=55)
        away = result["timing"]["away_seconds"]
        assert away and all(v > 0 for v in away.values())
        saved = json.loads((Path(d) / "log.json").read_text(encoding="utf-8"))
        assert saved["runs"][0]["timing"]["away_seconds"] == away
        assert "⏸️ Breaks" in out


class Sleepy:
    """A screen for the sleep timer: answers come from a queue, as in the app and the chat."""

    def __init__(self):
        import queue
        self.answers, self.notices, self.active_at = queue.Queue(), [], 0.0

    def notice(self, text):
        self.notices.append(text)

    def section(self, key):
        pass


def sleepy_pacer(screen, warn=0.15, stop=0.3):
    f.WARN_AFTER, f.STOP_AFTER = warn, stop
    lines = []
    p = f.Pacer(inp=lambda prompt="": screen.answers.get(), out=lines.append, screen=screen)
    p.tick = 0.02
    return p, p.timed(p.inp), lines


QUESTION = f.Prompt("Which?", "Which?", [("Enter", "skip"), f.STOP])


def test_the_sleep_timer_warns_then_stops_the_lesson_and_marks_the_wait_away():
    warn, stop = f.WARN_AFTER, f.STOP_AFTER
    try:
        screen = Sleepy()
        p, ask, lines = sleepy_pacer(screen)
        p.start("practice")
        assert ask(QUESTION) == ":q" and p.asleep
        assert screen.notices == [f.sleep_notice()] and "💤 Time's up" in "".join(lines)
        assert 0.25 < p.away["practice"] < 1
    finally:
        f.WARN_AFTER, f.STOP_AFTER = warn, stop


def test_activity_keeps_the_lesson_going_and_an_answer_is_returned():
    warn, stop = f.WARN_AFTER, f.STOP_AFTER
    try:
        screen = Sleepy()
        p, ask, _ = sleepy_pacer(screen)
        p.start("practice")

        def busy():
            for _ in range(25):            # half a second of typing and scrolling: longer than the stop
                screen.active_at = time.time()
                time.sleep(0.02)
            screen.answers.put("B")
        threading.Thread(target=busy, daemon=True).start()
        assert ask(QUESTION) == "B" and not p.asleep and "practice" not in p.away and not screen.notices
    finally:
        f.WARN_AFTER, f.STOP_AFTER = warn, stop


def test_stop_for_now_marks_the_whole_wait_away_and_some_waits_have_no_timer():
    warn, stop = f.WARN_AFTER, f.STOP_AFTER
    try:
        screen = Sleepy()
        p, ask, lines = sleepy_pacer(screen, warn=60, stop=120)
        p.start("reading")
        screen.answers.put(f.GONE)
        assert ask(QUESTION) == ":q" and p.asleep and "reading" in p.away and "⏹ Lesson stopped" in "".join(lines)
        p, ask, _ = sleepy_pacer(Sleepy(), warn=0.05, stop=0.1)
        p.start("anki")                    # the review is not timed
        threading.Timer(0.3, lambda: p.screen.answers.put("")).start()
        assert ask(f.Prompt("Press Enter when done", "Done?", [("Enter", "review finished")])) == "" and not p.asleep
        p.start("finish")                  # nor is a question without :q, such as y/N
        threading.Timer(0.3, lambda: p.screen.answers.put("n")).start()
        assert ask(f.Prompt("Add? [y/N]", "Add?", list(f.YES_NO))) == "n" and not p.asleep
    finally:
        f.WARN_AFTER, f.STOP_AFTER = warn, stop


def test_ignore_marks_the_current_sections_time_and_asks_again():
    answers, lines = iter([":ignore", "B"]), []
    p = f.Pacer(inp=lambda prompt="": next(answers), out=lines.append, clock=Clock(step=60))
    ask = p.timed(p.inp)
    p.start("reading")
    assert ask(QUESTION) == "B" and p.ignored == ["reading"] and "📖" not in "".join(lines)
    assert "Reading's time won't count" in "".join(lines)
    p.stop()
    assert p.counted("reading") == 0 and p.lesson_minutes() == 0 and p.seconds["reading"] > 0   # kept, not counted
    table = []
    f.timing_table(p, {"reading": 6}, table.append)
    assert "   📖 Reading: " in "".join(table) and "🚫 not counted" in "".join(table) and "   Total: 0 min (plan 6)" in table


def test_finished_after_a_break_leaves_the_review_out():
    prompts = []

    def inp(prompt=""):
        prompts.append(prompt)
        return "b" if "finished the review" in str(prompt) else ""
    with tempfile.TemporaryDirectory() as d:
        result, out, *_ = run(d, [], inp=inp)
    assert result["timing"]["ignored"] == ["anki"] and "🗂️ Anki review" in out and "🚫 not counted" in out
    assert any("finished after a break" in str(p) for p in prompts)


def test_a_pause_before_the_review_counts_nowhere():
    prompts = []

    def inp(prompt=""):
        prompts.append(str(prompt))
        return "p" if "start the review (p" in str(prompt) else ""
    with tempfile.TemporaryDirectory() as d:
        result, out, *_ = run(d, [], inp=inp)
    asked = [p for p in prompts if "review" in p]
    assert "Press Enter to start the review (p" in asked[0] and "Paused" in asked[1] and "finished the review" in asked[2]
    assert result["paused_seconds"] > 0 and "Take your time" in out and "anki" not in result["timing"]["ignored"]
    with tempfile.TemporaryDirectory() as d:       # Enter starts the review at once, with no pause logged
        result, out, *_ = run(d, [], inp=lambda prompt="": "")
    assert "paused_seconds" not in result and "Take your time" not in out
    clock = iter([0, 900])
    assert f.pause_before_review(lambda p="": "p", [].append, lambda: next(clock)) == 900


def test_a_pause_in_the_review_is_not_timed_and_the_page_gets_the_plan():
    prompts, presses = [], iter(["p", "", ""])

    def inp(prompt=""):
        prompts.append(prompt)
        return next(presses) if "finished the review" in str(prompt) or "go on" in str(prompt) else ""
    with tempfile.TemporaryDirectory() as d:
        result, out, *_ = run(d, [], inp=inp)
    start = next(p for p in prompts if "start the review (p" in str(p))
    assert set(start.data["anki"]) == {"minutes", "session", "reviews", "new", "carried", "synced", "learned"}
    review = [p.data["review"] for p in prompts if getattr(p, "data", None) and "review" in p.data]
    assert [r["paused"] for r in review] == [False, True, False] and result["paused_seconds"] > 0
    assert "anki" not in result["timing"]["ignored"]


def test_on_the_web_the_results_come_after_the_review():
    import web_screen  # noqa: PLC0415
    with tempfile.TemporaryDirectory() as d:
        _, out, *_ = run(d, [], screen=web_screen.WebScreen())
    assert out.index("Time to start the day's Anki review") < out.index("🎯 Result")
    with tempfile.TemporaryDirectory() as d:
        _, out, *_ = run(d, [])
    assert out.index("🎯 Result") < out.index("Time to start the day's Anki review")


def test_anki_minutes_override_and_clamps():
    p = f.Pacer(clock=Clock(step=60))
    p.start("reading")
    p.stop()
    assert f.anki_minutes_left(p, 55) == 40 and f.anki_minutes_left(p, 55, override=12) == 12
    p.seconds["reading"] = 3000
    assert f.anki_minutes_left(p, 55) == 10  # never less than the minimum


def test_stop_early_asks_before_adding_and_no_means_nothing_is_written():
    with tempfile.TemporaryDirectory() as d:
        _, out, prompts, fake, done = run(d, ["", ":q", "n"])  # intro, quit at the reading question, decline
    assert "Lesson stopped" in out and "Add the cards to Anki" in "".join(prompts)
    assert "addNote" not in fake.calls and done == []


def test_stop_early_yes_adds_cards():
    with tempfile.TemporaryDirectory() as d:
        _, out, _, fake, done = run(d, ["", ":q", "y"] + [""] * 5)
    assert "addNote" in fake.calls and done == ["4A-L01-T1"]


def test_incomplete_day_adds_nothing():
    with tempfile.TemporaryDirectory() as d:
        _, out, _, fake, done = run(d, [""] * 60, complete=False)
    assert "addNote" not in fake.calls and done == [] and "incomplete" in out


def test_no_pause_and_no_sync_and_no_limits():
    with tempfile.TemporaryDirectory() as d:
        _, out, prompts, fake, _ = run(d, [""] * 40, pause=False, sync=False, offer_limits=False)
    assert not any("Press Enter to continue" in p for p in prompts) and "sync" not in fake.calls
    assert "Sync skipped" in out and "saveDeckConfig" not in fake.calls


def test_limits_are_offered_with_a_yes_no_prompt_by_default():
    with tempfile.TemporaryDirectory() as d:
        fake = ta.FakeAnki(due=400, unseen=0, stats=(0, 0, 200), cfg=(20, 300))
        _, out, prompts, fake, _ = run(d, [""] * 60, anki=fake)
    assert any("Set daily limits" in p for p in prompts) and "carry over to tomorrow" in out


def test_failed_readings_do_not_crash():
    with tempfile.TemporaryDirectory() as d:
        day = te.day()
        ex = {"items": [], "warnings": []}
        lines = []
        f.run_lesson(day, 0, "d", None, cards(), ex, anki=ta.FakeAnki(), deck_words=lambda: [], mark_done=lambda ids: None,
                     log_path=Path(d) / "l.json", llm=te.router(), inp=lambda p="": "", out=lines.append, clock=Clock())
        assert "No readings today" in "\n".join(lines)


def test_reading_survives_a_missing_scene():
    class Stub:
        def start(self, key):
            pass

        def wait(self, msg):
            pass
    shown = []
    item = {"section": "4A-L01-T3", "scene": None, "review": False, "extra_words": [],
            "dialogue": [{"speaker": "A", "zh": "你好。", "en": "Hello."}]}
    f.reading({"items": [item]}, [], lambda items: True, Stub(), shown.append)
    assert any("你好" in s for s in shown)



def test_a_pairs_other_form_is_sent_to_colour_apart():
    assert f.negative_forms({"name": "来得及/来不及", "pattern": "来得及 / 来不及"}) == ["来不及"]
    assert f.negative_forms({"name": "不是……而是……", "pattern": "不是……，而是……"}) == []


def test_the_tutor_sees_the_run_it_is_in():
    class Tutor:
        day = run = None
        record = []
    tutor = Tutor()
    with tempfile.TemporaryDirectory() as d:
        result, *_ = run(d, [""] * 60, tutor=tutor)
    assert tutor.run is result and result["tutor"] is tutor.record

def test_waiting_for_qwen_at_a_question_is_not_study_time():
    now = [100.0]
    told = []
    class Clock:
        def section(self, key): told.append(("section", key))
        def learn_time(self, total, key, mine, running): told.append((round(total), key, running))
    p = f.Pacer(clock=lambda: now[0], screen=Clock())
    p.start("practice")
    now[0] += 30
    def judge(prompt):
        now[0] += 20              # Qwen marking the answer
        return {"verdict": "correct"}
    assert p.untimed(judge)("x") == {"verdict": "correct"}
    now[0] += 10
    assert round(p.learned("practice")) == 40 and p._open[0] == "practice"
    assert (30, "practice", True) in told and told.count(("section", "practice")) == 1   # the screen stays put
    assert any(t == (30, None, False) for t in told)                                    # stopped while it waited


def test_a_pause_stops_the_clock_and_counts_as_a_break():
    now = [100.0]
    told = []

    class Screen:
        pacer = None

        def section(self, key):
            pass

        def learn_time(self, total, key, seconds, running):
            told.append((total, key, seconds, running))
    screen = Screen()
    pacer = f.Pacer(clock=lambda: now[0], screen=screen)
    assert screen.pacer is pacer
    pacer.start("practice")
    now[0] += 60
    assert pacer.take_break() and not pacer.take_break()            # a second pause changes nothing
    assert told[-1] == (60, "practice", 60, False)          # stopped on the page
    now[0] += 300
    assert round(pacer.learned()) == 60                      # the pause isn't study time
    assert pacer.end_break() and told[-1][3] is True
    now[0] += 30
    pacer.stop()
    assert pacer.seconds["practice"] == 390 and pacer.away["practice"] == 300   # real time kept, the break marked
    assert round(pacer.learned("practice")) == 90


def test_a_pause_over_a_change_of_section_goes_to_each_section():
    now = [0.0]
    pacer = f.Pacer(clock=lambda: now[0])
    pacer.start("words")
    now[0] += 10
    pacer.take_break()
    now[0] += 20
    pacer.start("grammar")                                  # the lesson moved on while paused
    now[0] += 40
    pacer.end_break()
    assert pacer.away == {"words": 20, "grammar": 40}
    assert pacer.learned() == 10
    now[0] += 100
    pacer.take_break(ago=500)                                # hidden for 500 s, but the last break ended 100 s ago
    now[0] += 10
    pacer.end_break()
    assert pacer.away["grammar"] == 40 + 110                 # no second is a break twice

if __name__ == "__main__":
    names = [n for n in list(globals()) if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} passed")
