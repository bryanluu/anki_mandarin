"""Offline tests for the tutor. Run: python tests/test_tutor.py"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "study"))
sys.path.insert(0, str(ROOT / "tests"))
from prompt_toolkit.input import create_pipe_input  # noqa: E402

import test_exercises as te  # noqa: E402
import test_tui as tt  # noqa: E402
import tui  # noqa: E402
import tutor as t  # noqa: E402
from prompts import STOP, Prompt  # noqa: E402


def test_questions_for_the_tutor():
    assert t.question("??What does 并 mean?") == "What does 并 mean?" and t.question("？？并") == "并"
    assert t.question("?并") is None and t.question("??") is None and t.question("并") is None


def test_the_tutor_knows_the_lesson_and_the_screen_and_keeps_a_record():
    prompts = []
    tutor = t.Tutor(lambda p: (prompts.append(p), {"answer": "**并** (bìng) joins two verb phrases."})[1])
    tutor.day, tutor.cards = te.day(), {"材料": {"meanings": [{"gloss": "material"}]}}
    assert tutor.ask("What is 并?", "   ▶ 我需要材料", "Practice") == "并 (bìng) joins two verb phrases."
    assert "材料" in prompts[0] and "我需要材料" in prompts[0] and "What is 并?" in prompts[0]
    tutor.ask("And 由于?")
    assert "Earlier the student asked: What is 并?" in prompts[1]
    assert [r["question"] for r in tutor.record] == ["What is 并?", "And 由于?"] and tutor.record[0]["section"] == "Practice"


def test_the_tutor_sees_every_answered_question_numbered_as_shown():
    """Question 7 of 8 had scrolled out of the last screen lines, so the tutor skipped it (2026-12-27)."""
    prompts = []
    tutor = t.Tutor(lambda p: (prompts.append(p), {"answer": "ok"})[1])
    fix = {"kind": "fix", "word": "厨房", "wrong": "我在厨房做饭每天。", "right": "我每天在厨房做饭。",
           "en": "I cook in the kitchen every day.", "why": "Time comes before place."}
    tutor.run = {"items": [
        {"kind": "fix", "item": fix, "response": "我在厨房每天做饭。", "how": "judge", "correct": False,
         "judge": {"reason": "每天 goes before the place."}, "expected": fix["right"], "shown": [7, 8]},
        {"kind": "translate", "item": {"kind": "translate", "en": "x", "zh": "y", "word": "y"}, "response": "",
         "how": "skipped", "correct": False, "expected": "y", "shown": [8, 8], "warmup": "abc"}]}
    tutor.ask("Why were the last two wrong?")
    assert "Practice question 7 of 8 (Correct the sentence): 我在厨房做饭每天。" in prompts[0]
    assert "我在厨房每天做饭。 | wrong | Solution: 我每天在厨房做饭。 | Why: 每天 goes before the place." in prompts[0]
    assert "Warm-up question 8 of 8" in prompts[0] and "(none) | skipped" in prompts[0]
    assert t.Tutor().answers() == "(none yet)"


def test_a_failing_qwen_becomes_an_answer():
    assert t.Tutor(lambda p: 1 / 0).ask("x").startswith("Sorry") and t.Tutor(lambda p: {}).ask("x").startswith("Sorry")


def test_plain_mode_answers_questions_and_asks_again():
    feed, said = iter(["??What is 并?", "A"]), []
    ask = t.with_tutor(lambda p="": next(feed), said.append, t.Tutor(lambda p: {"answer": "It means and."}))
    assert ask("Letter? ") == "A" and said == ["   🦉 It means and."]


def test_the_app_opens_the_tutor_and_shows_its_answer():
    tutor = t.Tutor(lambda p: {"answer": "Use 并 between two verb phrases.\nFor example ..."})
    app = tui.StudyApp(input=create_pipe_input(), output=tt.Screen(100, 24), tutor=tutor)
    app.section("practice")
    app.prompt = Prompt("Say it", "Say it", [("Enter", "skip"), STOP])
    app.buffer.text = "??What is 并?"
    app.buffer.validate_and_handle()
    assert app.answers.empty() and app.viewed is app.tutor_view   # not an answer to the lesson
    for _ in range(100):
        if not app.tutor_view.thinking:
            break
        time.sleep(0.01)
    assert app.tutor_view.lines[-3:] == ["❓ What is 并?", "🦉 Use 并 between two verb phrases.", "   For example ..."]
    app.buffer.text = "Thanks"
    app.buffer.validate_and_handle()       # in the tutor, Enter asks
    assert app.answers.empty()
    assert any(f[1] == " 🦉 Tutor " for f in app._tabs()) and "ask" in tt.text(app._bar_rows()[0])
    app.toggle_tutor()
    assert app.viewed is app.current
    keys = tt.text(sum(app._bar_rows(), []))
    assert "^T tutor" in keys and "^R text view" in keys



def test_help_opens_with_ctrl_g_its_tab_or_colon_help_and_lists_every_key():
    app = tui.StudyApp(input=create_pipe_input(), output=tt.Screen(120, 24), tutor=t.Tutor(lambda p: {}))
    app.section("practice")
    app.prompt = Prompt("Say it", "Say it", [("Enter", "skip"), STOP])
    page = "\n".join(app.help_view.lines)
    for key in ("^G", "^T", "^R", "^Y", "^P/^N", "Esc", "??question", "?word", ":q", "Drag over text"):
        assert key in page, key
    app.toggle_help()
    assert app.viewed is app.help_view and "^G returns" in tt.text(app._ask_rows())
    app.back()
    assert app.viewed is app.current
    app.buffer.text = ":help"
    assert "Enter show help" in tt.text(app._bar_rows()[0])
    app.buffer.validate_and_handle()
    assert app.viewed is app.help_view and app.answers.empty()
    tab = next(f for f in app._tabs() if len(f) == 3 and "❔" in f[1])
    assert "Help" in tab[1]
    assert "^G help" in tt.text(sum(app._bar_rows(), []))


def test_plain_mode_prints_the_help():
    feed, said = iter([":help", "A"]), []
    assert t.with_tutor(lambda p="": next(feed), said.append, t.Tutor())("? ") == "A" and "??question" in said[0]


def test_hints_not_the_answer_while_a_question_is_open():
    prompts = []
    tutor = t.Tutor(lambda p: (prompts.append(p), {"answer": "Use 疼 (téng)."})[1])
    tutor.ask("How do I say it hurts?", open_question=True)
    tutor.ask("What was the answer?", open_question=False)
    tutor.ask("And this one?")
    assert "not the full answer" in prompts[0] and "don't name\nit" in prompts[0] and "unless the\nstudent says they want the answer" in prompts[0]
    assert "If the student asks for the answer to a question, give it." in prompts[1] and "not the full" not in prompts[1]
    assert "If the screen shows a question the student has not answered yet" in prompts[2]
    assert tutor.record[0]["hints"] is True and "hints" not in tutor.record[1]


def test_the_words_it_names_come_back_checked():
    reply = t.Tutor(lambda p: {"answer": "Say 我的腿很疼 (téng): 疼 means hurt; 腿 is leg.",
                               "words": [{"word": "疼", "pinyin": "téng"}, {"word": "腿", "pinyin": "tuǐ"}, {"word": "疼"},
                                         {"word": "hurt"}, {"word": "头"}, "腿", {"word": "我的腿很疼我的腿很疼"}]}).reply("hurt?")
    assert reply["words"] == [{"word": "疼", "pinyin": "téng"}, {"word": "腿", "pinyin": "tuǐ"}]   # Chinese, in the answer, once
    assert t.Tutor(lambda p: {"answer": "Fine.", "words": "疼"}).reply("x")["words"] == []
    assert t.Tutor(lambda p: {"answer": ""}).reply("x") == {"answer": "Sorry, Qwen gave an empty answer. Try asking another way.", "words": []}


def test_a_question_opens_until_its_result():
    from prompts import Prompt
    now = t.still_open(Prompt("q", data={"question": {"kind": "fill"}}), False)
    assert now is True and t.still_open("plain line", now) is True
    assert t.still_open(Prompt("✅", data={"result": {}}), now) is False

if __name__ == "__main__":
    tests = [x for x in list(globals()) if x.startswith("test_")]
    for x in tests:
        globals()[x]()
    print(f"{len(tests)} passed")
