"""Tests for web_screen: the lesson as events for a browser. No server, no browser: listeners record."""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
import lesson_flow as f  # noqa: E402
import web_screen as ws  # noqa: E402
from prompts import ASLEEP, STOP, Prompt  # noqa: E402

QUESTION = Prompt("\n   Answer (A-D) ▶ ", "Which one?", [("A-D", "choose"), ("Enter", "skip"), STOP])


def until(check):
    for _ in range(500):
        if check():
            return
        time.sleep(0.01)
    raise AssertionError("waited too long")


def ask(screen, prompt):
    got = []
    thread = threading.Thread(target=lambda: got.append(screen.inp(prompt)), daemon=True)
    thread.start()
    until(lambda: screen.asking not in (None, -1))
    return thread, got


def of(events, kind):
    return [e for e in events if e["type"] == kind]


def test_questions_results_and_prompts_bring_their_data():
    screen, seen = ws.WebScreen(), []
    screen.listen(seen.append)
    screen.section("practice")
    question = {"kind": "translate", "n": 1, "total": 2, "en": "I need it.", "word": "材料", "text": "4A-L01-T1"}
    screen.out(Prompt("🌐 1/2 · Translate into Chinese", progress=(1, 2), data={"question": question}))
    screen.out(Prompt("   ❌ Answer: 我需要材料。", data={"result": {"verdict": "bad", "yours": "我要。", "section": "x"}}))
    assert of(seen, "question") == [{"type": "question", "section": "practice", **question}]
    screen.out(Prompt("🆕 1/6   出行", data={"word": {"word": "出行"}}))
    screen.out(Prompt("📐 既……又……", data={"grammar": {"name": "既……又……"}}))
    assert of(seen, "word") == [{"type": "word", "section": "practice", "word": "出行"}]
    assert of(seen, "grammar") == [{"type": "grammar", "section": "practice", "name": "既……又……"}]
    assert of(seen, "result") == [{"type": "result", "section": "practice", "verdict": "bad", "yours": "我要。"}]
    assert len(of(seen, "line")) == 4                                  # the lines still come, as before
    again = Prompt("   Answer in Chinese ▶ ", "Answer in Chinese", [STOP], data={"retry": "Answer in Chinese", "word": "材料"})
    thread, got = ask(screen, again)
    assert of(seen, "prompt")[-1]["data"] == {"retry": "Answer in Chinese", "word": "材料"}
    screen.answer(of(seen, "prompt")[-1]["id"], "我需要材料。")
    thread.join(2)
    assert got == ["我需要材料。"]


def test_lines_come_as_styled_spans_and_rules_are_left_out():
    screen, seen = ws.WebScreen(), []
    screen.listen(seen.append)
    screen.section("reading")
    screen.out("王静：你好！\n" + "─" * 20 + "\n   A. 他去了")
    lines = of(seen, "line")
    assert len(lines) == 2 and lines[0]["section"] == "reading"
    assert "".join(t for _, t in lines[0]["spans"]) == "王静：你好！"
    assert lines[0]["spans"][0] == ["name", "王静"]                          # the speaker has its own style
    assert all(not s.startswith("class:") for s, _ in lines[1]["spans"])


def test_a_question_becomes_buttons_and_choices_and_takes_one_answer():
    screen, seen = ws.WebScreen(), []
    screen.listen(seen.append)
    screen.out("   A. 去\n   B. 来")
    thread, got = ask(screen, QUESTION)
    prompt = of(seen, "prompt")[-1]
    assert prompt["choices"] == ["A", "B"] and prompt["text"] == "Which one?"
    assert [b["label"] for b in prompt["buttons"]] == ["choose", "skip", "⏹ stop"]
    assert [b["send"] for b in prompt["buttons"]] == ["A-D", "", ":q"]
    assert not screen.answer(prompt["id"] + 1, "A")                        # not the question asked
    assert screen.answer(prompt["id"], "B")
    assert not screen.answer(prompt["id"], "A")                            # a second tab is too late
    thread.join(2)
    assert got == ["B"] and of(seen, "answered")[-1] == {"type": "answered", "id": prompt["id"], "text": "B"}


def test_a_tab_that_connects_late_gets_the_lesson_so_far():
    screen = ws.WebScreen()
    screen.plan({"reading": 15}, 55)
    screen.section("reading")
    screen.out("你好")
    late = []
    replay = screen.listen(late.append)
    assert [e["type"] for e in replay] == ["plan", "section", "line"]
    screen.out("再见")
    assert [e["type"] for e in late] == ["line"]                           # only what's new
    screen.forget(late.append)
    screen.out("again")
    assert len(late) == 1


def test_stop_now_at_a_question_or_at_the_next_one():
    screen = ws.WebScreen()
    thread, got = ask(screen, QUESTION)
    screen.stop()
    thread.join(2)
    assert got == [":q"]
    screen.stop()                                                          # busy: the next question stops it
    assert screen.inp(QUESTION) == ":q" and not screen.stopping


def test_the_sleep_timer_notice_and_stop_the_lesson():
    screen, seen = ws.WebScreen(), []
    screen.listen(seen.append)
    pacer = f.Pacer(inp=screen.inp, out=screen.out, screen=screen)
    pacer.tick = 0.01
    pacer.start("reading")
    ask_ = pacer.timed(screen.inp)
    got = []
    thread = threading.Thread(target=lambda: got.append(ask_(QUESTION)), daemon=True)
    thread.start()
    until(lambda: screen.asking not in (None, -1))
    screen.notice("⏰ Still there?")
    assert of(seen, "notice")[-1]["text"] == "⏰ Still there?"
    screen.here()
    assert of(seen, "notice")[-1]["text"] is None
    screen.gone()
    thread.join(2)
    assert got == [":q"] and screen.slept and pacer.asleep


def test_a_tap_with_no_notice_resets_the_timer_quietly():
    now = [100.0]
    screen, seen = ws.WebScreen(clock=lambda: now[0]), []
    screen.listen(seen.append)
    now[0] = 400.0
    screen.here()                           # turning a word page: the sleep timer hears of it
    assert screen.active_at == 400.0
    assert of(seen, "notice") == []         # and nothing is kept for it
    screen.notice("⏰ Still there?")
    screen.here()
    screen.here()
    assert [e["text"] for e in of(seen, "notice")] == ["⏰ Still there?", None]


def test_asleep_from_the_timer_ends_the_question():
    screen = ws.WebScreen()
    thread, got = ask(screen, QUESTION)
    screen.answers.put(ASLEEP)
    thread.join(2)
    assert got == [ASLEEP] and screen.slept


class Tutor:
    def __init__(self):
        self.open = []   # whether a question was open, at each question to the tutor

    def reply(self, asked, screen, section=None, open_question=None):
        self.open.append(open_question)
        return {"answer": f"{asked} means and.", "words": [{"word": "和", "pinyin": "hé"}]}


def test_tutor_questions_and_help_are_answered_and_the_question_comes_back():
    screen, seen = ws.WebScreen(), []
    screen.listen(seen.append)
    tutor = Tutor()
    screen.attach(tutor)
    thread, got = ask(screen, QUESTION)
    first = of(seen, "prompt")[-1]["id"]
    screen.answer(first, "??和")
    until(lambda: len(of(seen, "prompt")) == 2)
    assert of(seen, "tutor")[-1] == {"type": "tutor", "question": "和", "answer": "和 means and.",
                                     "words": [{"word": "和", "pinyin": "hé"}]}
    assert tutor.open == [False]   # no exercise asked here: no hints-only
    screen.answer(of(seen, "prompt")[-1]["id"], ":help")
    until(lambda: len(of(seen, "prompt")) == 3)
    assert of(seen, "help") and any("Telegram" in line for line in of(seen, "help")[-1]["lines"])
    screen.answer(of(seen, "prompt")[-1]["id"], "A")
    thread.join(2)
    assert got == ["A"]


def test_reset_starts_a_fresh_lesson():
    screen = ws.WebScreen()
    screen.out("old lesson")
    screen.reset()
    screen.out("✅ Anki is open.")
    assert screen.attach("tutor") is screen and screen.tutor == "tutor"
    assert [e["type"] for e in screen.events] == ["started", "line"]
    screen.ended("🏁 Done")
    assert screen.events[-1] == {"type": "ended", "text": "🏁 Done", "slept": False}


def test_keys_have_icons_and_typed_keys_have_no_button():
    labels = [b["label"] for b in ws.keys([("word", "look up"), ("Enter", "start the review"), ("p", "pause first")])]
    assert labels == ["start the review", "☕ pause first"]


def test_the_background_writing_is_sent_as_it_goes_and_only_when_it_changes():
    import generation  # noqa: PLC0415
    gate = threading.Event()

    def write(say):
        say("Writing the reading...")         # a step begins (lines ending in ... are steps)
        say("  some detail")                  # not a change the page needs
        gate.wait(5)
        say("Checking it...")
        return {"text": 1}, []

    material = generation.Generation()
    material.add("reading", "📖", "Reading", write, steps=2)
    material.add("words", "🆕", "New words", lambda say: ({}, ["no cards"]), steps=1)
    screen, seen = ws.WebScreen(), []
    screen.listen(seen.append)
    screen.attach(None, material)
    first = of(seen, "material")[0]
    assert [(j["key"], j["state"]) for j in first["jobs"]] == [("reading", "waiting"), ("words", "waiting")]
    assert (first["done"], first["total"]) == (0, 3)
    material.start()
    until(lambda: any(j["state"] == "writing" for e in of(seen, "material") for j in e["jobs"]))
    sent = len(of(seen, "material"))
    gate.set()
    until(lambda: of(seen, "material")[-1]["jobs"][1]["state"] == "trouble")
    last = of(seen, "material")[-1]
    assert last["jobs"][0]["state"] == "ready" and last["jobs"][0]["done"] == 2
    assert last["jobs"][1]["problems"] == ["no cards"] and (last["done"], last["total"]) == (3, 3)
    states = [tuple((j["state"], j["done"]) for j in e["jobs"]) for e in of(seen, "material")]
    assert len(states) == len(set(states)) and sent < len(states)   # each one says something new
    screen.reset()
    assert screen.material is None and not of(screen.listen(lambda e: None), "material")


def test_waiting_for_a_part_names_it():
    import generation  # noqa: PLC0415
    screen, seen = ws.WebScreen(), []
    screen.listen(seen.append)
    screen.loading(generation.Job("grammar", "📐", "Grammar", None, 3))
    screen.loading(None)
    assert [e["job"] for e in of(seen, "loading")] == [{"key": "grammar", "emoji": "📐", "title": "Grammar"}, None]


def test_selected_text_is_looked_up_with_the_lessons_lookup_and_ticks_go_to_every_tab():
    screen, seen = ws.WebScreen(), []
    screen.listen(seen.append)
    screen.look_up("出行")
    assert of(seen, "lookup")[-1]["result"]["note"] == "Look-up works during a lesson."

    class FakeLookup:
        ticks, shown, kept = False, None, {}

        def ask(self, text, section):
            return {"kind": "word", "word": text, "section": section}

        def keep(self, word, yes):
            self.kept[word] = yes
            return word == "出行"
    look = FakeLookup()
    screen.use_lookup(look)
    screen.section("reading")
    screen.look_up("  出行\n ")
    assert [e["result"] for e in of(seen, "lookup")[-2:]] == [None, {"kind": "word", "word": "出行", "section": "reading"}]
    assert look.ticks                                                     # the page's ticks choose the cards
    look.shown("?出行", {"kind": "word"})                                  # a typed look-up comes as a card too
    assert of(seen, "lookup")[-1] == {"type": "lookup", "text": "?出行", "result": {"kind": "word"}}
    screen.keep("出行", True)
    screen.keep("别的", True)
    assert of(seen, "kept") == [{"type": "kept", "word": "出行", "keep": True}]
    screen.reset()
    assert screen.lookup is None


def test_question_and_result_lines_are_marked_and_the_solution_is_never_sent():
    screen, seen = ws.WebScreen(), []
    screen.listen(seen.append)
    screen.section("practice")
    data = {"question": {"kind": "fix", "n": 1, "total": 1}, "check": {"solution": "这条路很宽。"}}
    screen.out(Prompt("🔧 1/1 · Correct the sentence", data=data))
    screen.out(Prompt("   这个路很款。", data={"part": "question"}))       # exercises.drawn_line
    screen.out("   🚫 Practice's time won't count.")                     # not the question's: shown
    assert "这条路很宽" not in str(seen) and screen.solution == "这条路很宽。"
    screen.out(Prompt("   ❌ Answer: 这条路很宽。", data={"result": {"verdict": "bad"}}))
    screen.out(Prompt("      More natural: 这条路很宽。", data={"part": "result"}))   # exercises.drawn_line
    screen.out("")
    screen.out("🎯 Result: 0/1 correct")
    parts = [(e.get("part"), "".join(t for _, t in e["spans"])) for e in of(seen, "line")]
    assert parts[:4] == [("question", "🔧 1/1 · Correct the sentence"), ("question", "   这个路很款。"),
                         (None, "   🚫 Practice's time won't count."), ("result", "   ❌ Answer: 这条路很宽。")]
    assert parts[4] == ("result", "      More natural: 这条路很宽。")
    assert parts[-1] == (None, "🎯 Result: 0/1 correct") and screen.solution == ""


def test_dictation_slips_against_the_solution_or_the_word_list_and_fixes_are_kept():
    screen, seen = ws.WebScreen(), []
    screen.listen(seen.append)
    screen.out(Prompt("🌐 1/1", data={"question": {"kind": "translate"}, "check": {"solution": "这条路很宽。"}}))
    screen.check_dictation("这个路很款。", against_solution=True)
    assert [s["typed"] for s in of(seen, "dictation")[-1]["slips"]] == ["款"]
    screen.check_dictation("我想去鞋校学习")
    assert of(seen, "dictation")[-1]["text"] == "我想去鞋校学习" and of(seen, "dictation")[-1]["slips"][0]["typed"] == "鞋"
    screen.slip("款", "宽")
    assert screen.slips == [{"typed": "款", "picked": "宽", "section": None}]


def test_the_learn_time_clock():
    now = [100.0]
    screen, seen = ws.WebScreen(clock=lambda: now[0]), []
    screen.listen(seen.append)
    pacer = f.Pacer(clock=lambda: now[0], screen=screen)
    pacer.earlier = 600
    pacer.start("reading")
    now[0] += 30
    pacer.stop()                      # waiting for Qwen
    pacer.start("reading")
    now[0] += 15
    pacer.start("words")
    clocks = [(e["total"], e["key"], e["seconds"], e["running"]) for e in of(seen, "clock")]
    assert clocks == [(600, "reading", 0, True), (630, None, 0, False), (630, "reading", 30, True), (645, "words", 0, True)]
    assert [e["at"] for e in of(seen, "clock")] == [100.0, 130.0, 130.0, 145.0]   # the server's time: the page counts from it


def test_lines_drawn_from_data_are_tagged_and_the_rest_are_not():
    screen, seen = ws.WebScreen(), []
    screen.listen(seen.append)
    screen.section("anki")
    with f.drawn(screen, "plan"):
        screen.out("⏱️ The lesson took 20 min\n  Speed: 8s per review\n  ⚠️ Anki only shows 10 new cards a day\n  Limits updated.")
    with f.drawn(screen, "results"):
        screen.out("🎯 Result: 1/2 correct\n   ❌ Comprehension: 0/1\n   🔁 To revisit: 手指\n🎯 Whole lesson, with the earlier part: 3/5 correct")
        screen.out("   📖 Reading: 6 min (plan 6, +0)\n   🆕 New words: 2 min (🚫 not counted, plan 8)")
    screen.out("⚠️ Sync skipped")
    parts = [(e.get("part"), "".join(t for _, t in e["spans"])) for e in of(seen, "line")]
    hidden = [t for p, t in parts if p]
    assert hidden == ["⏱️ The lesson took 20 min", "  Speed: 8s per review", "🎯 Result: 1/2 correct", "   ❌ Comprehension: 0/1",
                      "   📖 Reading: 6 min (plan 6, +0)"], hidden
    assert (None, "  ⚠️ Anki only shows 10 new cards a day") in parts and (None, "   🆕 New words: 2 min (🚫 not counted, plan 8)") in parts
    with f.drawn(object(), "plan"):   # another screen: nothing changes
        pass


def test_a_question_says_which_names_it_has_and_their_colours():
    import tui
    tui.SPEAKERS.clear()
    tui.know_speakers(["安妮"])
    screen, events = ws.WebScreen(), []
    screen.listen(events.append)
    screen.out(Prompt("q", data={"question": {"kind": "mcq", "q": "安妮点了什么？", "options": ["牛肉面", "李文的米饭"]}}))
    asked = next(e for e in events if e["type"] == "question")
    assert asked["names"] == {"安妮": "who0", "李文": "name"}
    tui.SPEAKERS.clear()


def test_a_reading_text_starts_its_own_page():
    screen, events = ws.WebScreen(), []
    screen.listen(events.append)
    screen.section("reading")
    screen.out(Prompt("\n📖  Reading 1/2   4A-L03-T3", data={"item": {"n": 1, "total": 2, "title": "4A-L03-T3", "kind": "text"}}))
    item = next(e for e in events if e["type"] == "item")
    assert (item["n"], item["total"], item["title"], item["section"]) == (1, 2, "4A-L03-T3", "reading")
    heading = [e for e in events if e["type"] == "line" and "Reading 1/2" in "".join(t for _, t in e["spans"])]
    assert heading and all(e.get("part") == "item" for e in heading)   # drawn as the page's own header

def test_the_tutor_gives_hints_while_an_exercise_waits_for_its_answer():
    screen, seen = ws.WebScreen(), []
    screen.listen(seen.append)
    tutor = Tutor()
    screen.attach(tutor)
    screen.out(Prompt("q", data={"question": {"kind": "translate", "en": "My leg hurts."}}))
    screen.ask_tutor("How do I say hurt?")
    screen.out(Prompt("✅", data={"result": {"verdict": "good"}}))
    screen.ask_tutor("And leg?")
    assert tutor.open == [True, False]
    asked = [e for e in of(seen, "tutor") if e["answer"]]
    assert asked[0]["hints"] is True and "hints" not in asked[1]



def test_pause_stops_the_lesson_clock_and_every_tab_hears_it():
    from lesson_flow import Pacer
    screen, seen = ws.WebScreen(), []
    screen.listen(seen.append)
    screen.pause()                                   # no lesson yet: nothing to pause
    assert not of(seen, "pause")
    now = [0.0]
    pacer = Pacer(clock=lambda: now[0], screen=screen)
    pacer.start("practice")
    now[0] += 5
    screen.pause(auto=True)
    screen.pause()                                   # already paused
    pauses = of(seen, "pause")
    assert len(pauses) == 1 and pauses[0]["paused"] is True and pauses[0]["auto"] is True
    assert of(seen, "clock")[-1]["running"] is False
    assert of(screen.listen(lambda e: None), "pause")[-1]["paused"] is True   # a tab that connects now sees it
    now[0] += 50
    screen.resume()
    assert of(seen, "pause")[-1] == {"type": "pause", "paused": False} and of(seen, "clock")[-1]["running"] is True
    assert pacer.away == {"practice": 50}
    screen.pause()
    screen.stop()                                    # Stop on the pause screen
    assert of(seen, "pause")[-1]["paused"] is False and screen.paused is None

if __name__ == "__main__":
    tests = [(n, fn) for n, fn in sorted(globals().items()) if n.startswith("test_") and callable(fn)]
    for name, fn in tests:
        fn()
    print(f"{len(tests)} passed")
