"""Offline tests for the full-screen app, with simulated keys. Run: python tests/test_tui.py"""
import base64
import contextlib
import io
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prompt_toolkit.data_structures import Size  # noqa: E402
from prompt_toolkit.input import DummyInput, create_pipe_input  # noqa: E402
from prompt_toolkit.output import DummyOutput  # noqa: E402

import ai_lesson as a  # noqa: E402
import generation as g  # noqa: E402
import lesson_flow as f  # noqa: E402
import test_lesson_flow as tf  # noqa: E402
import test_warmup as tw  # noqa: E402
import tui  # noqa: E402
from prompts import STOP, YES_NO, Prompt  # noqa: E402

ENTER, CTRL_C, ESC, PGUP, PGDN, CTRL_P, CTRL_Y = "\r", "\x03", "\x1b", "\x1b[5~", "\x1b[6~", "\x10", "\x19"
ASK = Prompt("   Say it (? helps)\n   ▶ ", "Say it", [("Enter", "skip"), ("!", "bad item"), STOP])


class Screen(DummyOutput):
    def __init__(self, columns=80, rows=24):
        self.size, self.raw = Size(rows=rows, columns=columns), ""

    def get_size(self):
        return self.size

    def write_raw(self, data):
        self.raw += data


def until(check, what="the app"):
    for _ in range(500):
        if check():
            return
        time.sleep(0.01)
    raise AssertionError(f"timed out waiting for {what}")


def drive(lesson, user, columns=80, rows=24, material=None):
    """Run lesson(app) with user(app, press, answer) typing in another thread.
    Returns (app, printed on exit, what run() raised)."""
    failed, raised, printed = [], None, io.StringIO()
    with create_pipe_input() as keys, contextlib.redirect_stdout(printed):
        app = tui.StudyApp(keys, Screen(columns, rows), material=material)
        app.sent, send = [], app._answer
        app._answer = lambda reply: (app.sent.append(reply), send(reply))

        def press(text, check=None):
            keys.send_text(text)
            until(check) if check else time.sleep(0.05)

        def answer(text=""):
            until(lambda: app.prompt is not None, "a question")
            count = len(app.sent)
            press(text + ENTER, lambda: len(app.sent) > count)

        def typing():
            try:
                user(app, press, answer)
                until(lambda: app.last_prompt and app.last_prompt == "Press Enter to close" or app.error, "the end")
                if not app.error:
                    answer()
            except BaseException as e:  # noqa: BLE001
                failed.append(e)
                app.error = app.error or RuntimeError("test failed")
                app.app.loop.call_soon_threadsafe(app._exit)
        thread = threading.Thread(target=typing, daemon=True)
        thread.start()
        try:
            app.run(lesson)
        except BaseException as e:  # noqa: BLE001
            raised = e
        thread.join(5)
    if failed:
        raise failed[0]
    return app, printed.getvalue(), raised


def text(fragments):
    return "".join(x[1] for x in fragments)


def test_wrap_chinese_english_indent_and_zero_width():
    assert tui.wrap("   我需要很多材料", 9) == ("   我需要", "   很多材", "   料")
    assert tui.wrap("one two three", 8) == ("one two", "three")
    assert tui.wrap("  • hello there friend", 12) == ("  • hello", "  there", "  friend")
    assert tui.wrap("abcdefghij", 4) == ("abcd", "efgh", "ij") and tui.wrap("", 10) == ("",)
    for line in ("我用 Python 学习中文 every single day，很有意思！", "   1. 加油加油加油加油 (Good luck!)"):
        for width in range(4, 40):
            rows = tui.wrap(line, width)
            assert all(tui.get_cwidth(r) <= width for r in rows), (width, rows)
            assert "".join("".join(rows).split()) == "".join(line.split())
    assert tui.original(tui.clean("a\tb")) == "a    b"


def test_emoji_take_two_cells_and_are_drawn_and_copied_whole():
    for emoji in ("✏️", "🗂️", "⚠️", "⏱️"):
        laid_out = tui.clean(f"{emoji} Practice")
        assert tui.get_cwidth(laid_out) == 11 and tui.original(laid_out) == f"{emoji} Practice"
        drawn = tui.Char(laid_out[0])
        assert (drawn.char, drawn.width) == ("  \b\b" + emoji, 2)
    app = tui.StudyApp(DummyInput(), Screen())
    app.out("✏️ 1/2 · Fill")
    assert app.section_text() == "✏️ 1/2 · Fill"
    assert set(tui.paint(tui.clean("  ⚠️ careful"))) == {"class:slip"}


def test_bar_never_splits_an_option():
    rows = tui.pack([("Enter", "skip"), ("?", "show pinyin"), (":q", "stop")], 26)
    assert [text(r) for r in rows] == ["Enter skip", "? show pinyin · :q stop"]


def test_long_new_text_starts_at_its_beginning_and_short_text_at_the_end():
    s = tui.Section("x", "x", "X")
    s.lines = [str(n) for n in range(30)]
    assert s.first_row(40, 10)[0] == 0      # taller than the screen: start where it begins
    s.unread = 25
    assert s.first_row(40, 10)[0] == 20     # fits: show the end
    s.top = 3
    assert s.first_row(40, 10)[0] == 3


def test_answers_reach_the_lesson_and_hints_stay_out_of_the_text():
    got = []

    def lesson(app):
        app.section("practice")
        app.out(Prompt("\n✏️ 1/2 · Fill", progress=(1, 2)))
        got.extend([app.inp(ASK), app.inp(ASK)])
        return "result"

    def user(app, press, answer):
        until(lambda: app.prompt)
        assert "skip" in text(app._bar_rows()[0]) and text(app._ask_rows()) == "Say it"
        assert "Practice" in text(app._tabs()) and "1/2" in text(app._tabs())
        answer("我需要材料")
        answer("")
    app, printed, raised = drive(lesson, user)
    assert got == ["我需要材料", ""] and raised is None and app.result == "result"
    shown = app.sections["practice"].lines
    assert [tui.original(x) for x in shown] == ["✏️ 1/2 · Fill", "   ▶ 我需要材料"]
    assert "✏️ 1/2 · Fill" in printed and "▶ 我需要材料" in printed and "(? helps)" in printed


def test_your_answer_turns_green_yellow_or_red_once_judged():
    app = tui.StudyApp(input=create_pipe_input(), output=DummyOutput())
    app.section("practice")
    for answer, verdict, style in (("我需要材料", "   ✅ Correct", "class:mark.good"), ("我要材料", "   🟡 Accepted, with a small slip", "class:mark.slip"),
                                   ("材料我需要", "   ❌ Answer: 我需要材料", "class:mark.bad"), ("?材料", "   材料  cáiliào", None)):
        app.answers.put(answer)
        app.inp(ASK)
        line = app.current.lines[-1]
        assert line.style is None   # still being checked
        app.out(verdict)
        assert line.style == style, (answer, line.style)
        app.body.width = 80
        drawn = app.body.draw(line, "", 0, len(line))
        assert (style or "class:mark") in [s for s, _ in drawn]


def test_look_back_scroll_and_enter_returns_without_answering():
    got = []

    def lesson(app):
        app.out("\n".join(f"line {n}" for n in range(60)))
        app.section("reading")
        app.out("the text")
        got.append(app.inp(ASK))

    def user(app, press, answer):
        until(lambda: app.prompt)
        press("abc")
        press(CTRL_P, lambda: app.viewed.key == "intro")
        assert app.viewed.top == 0 and "Looking back at Intro" in text(app._ask_rows())
        press(PGDN, lambda: app.viewed.top > 0)
        press(PGUP, lambda: app.viewed.top == 0)
        press("\x06", lambda: app.viewed.top > 0)  # Ctrl-F and Ctrl-B, for keyboards without PgUp/PgDn
        press("\x02", lambda: app.viewed.top == 0)
        press(ENTER, lambda: app.viewed.key == "reading")
        assert app.prompt and not got
        press(CTRL_P, lambda: app.viewed.key == "intro")
        press(ESC, lambda: app.viewed.key == "reading")
        answer("d")
    drive(lesson, user)
    assert got == ["abcd"]


def mouse(kind, x, y, button=None):
    from prompt_toolkit.data_structures import Point
    from prompt_toolkit.mouse_events import MouseButton, MouseEvent
    return MouseEvent(Point(x=x, y=y), kind, button or MouseButton.LEFT, frozenset())


def test_dragging_selects_and_letting_go_copies():
    from prompt_toolkit.mouse_events import MouseEventType as M
    app = tui.StudyApp(input=create_pipe_input(), output=Screen(30, 24))
    app.section("practice")
    app.out("   房东又向我介绍了一下房子里的东西，并告诉我")   # wraps at 30 columns
    app.out("   second line")
    body = app.body
    body.create_content(30, 10)
    assert len(body.shown) == 3
    body.mouse_handler(mouse(M.MOUSE_DOWN, 5, 0))               # on 又: prompt_toolkit counts characters, not columns
    assert app.selection.start == (0, 5)
    body.mouse_handler(mouse(M.MOUSE_MOVE, 6, 2))               # into "second"
    assert "class:selected" in str(body.draw(*body.shown[1], row=1))
    body.mouse_handler(mouse(M.MOUSE_UP, 6, 2, button=None))
    data = app.app.output.raw.split("\x1b]52;c;")[1].split("\x07")[0]
    assert base64.b64decode(data).decode() == "又向我介绍了一下房子里的东西，并告诉我\n   sec"
    assert app.note.startswith("Copied: 又向我")
    raw = app.app.output.raw
    body.mouse_handler(mouse(M.MOUSE_DOWN, 4, 2))               # a plain click copies nothing
    body.mouse_handler(mouse(M.MOUSE_UP, 4, 2))
    assert app.app.output.raw == raw and app.selection is None


def test_the_wheel_scrolls():
    from prompt_toolkit.mouse_events import MouseEventType as M
    app = tui.StudyApp(input=create_pipe_input(), output=Screen(30, 24))
    app.section("practice")
    for n in range(40):
        app.out(f"line {n}")
    app.current.unread = 40   # all read: the end is on screen
    app.body.create_content(30, 10)
    app.body.mouse_handler(mouse(M.SCROLL_UP, 0, 0))
    assert app.current.top == 27


def test_enter_says_it_sends_what_was_typed():
    app = tui.StudyApp(input=create_pipe_input(), output=Screen(120, 24))
    app.section("practice")
    app.prompt = Prompt("Say it", "Say it", [("Enter", "skip"), ("!", "bad item"), STOP])
    assert "Enter skip" in text(app._bar_rows()[0])
    rows = len(app._bar_rows())
    app.buffer.text = "D"
    assert text(app._bar_rows()[0]) == "Enter answer · Esc Esc, ^C or :q stop" and len(app._bar_rows()) == rows
    fix = [("Enter", "skip"), ("?", "show pinyin"), ("ok", "already correct"), ("?word", "look up"), ("!", "bad item"), STOP]
    for typed, does in ((":ignore", "don't count this part's time"), ("?材料", "look up"), ("?", "show pinyin"), ("!", "flag bad item"), ("没问题", "already correct"), (":q", "stop"), ("我需要材料", "answer")):
        assert app.enter_does(typed, fix) == does, typed
    mcq = [("Enter", "skip"), ("word", "look up"), ("!", "bad item"), STOP]
    assert app.enter_does("材料", mcq) == "look up" and app.enter_does("B", mcq) == "answer"
    assert app.enter_does("!", [("Enter", "skip"), STOP]) == "answer"       # no ! here: it is an answer
    assert app.enter_does("y", [("Enter", "no"), ("y", "yes")]) is None      # a choice keeps its keys
    app.prompt = Prompt("Press Enter", "Press Enter", [("Enter", "continue"), ("?word", "look up"), STOP])
    app.buffer.text = "名词"
    assert "Enter look up" in text(app._bar_rows()[0])
    app.buffer.text = "ok"
    assert app.enter_does("ok", app.prompt.actions) == "continue"
    app.buffer.text = " "
    assert "Enter continue" in text(app._bar_rows()[0]) and "look up" in text(app._bar_rows()[0])


def test_esc_twice_in_the_lesson_stops_it_but_esc_elsewhere_goes_back():
    now = [100.0]
    app = tui.StudyApp(input=create_pipe_input(), output=Screen(120, 24), clock=lambda: now[0])
    app.section("reading")
    app.out("text")
    app.section("practice")
    app.prompt = Prompt("Say it", "Say it", [("Enter", "skip"), STOP])
    app.viewed = app.sections["reading"]
    app.back()                                   # looking back: Esc returns
    assert app.viewed is app.current and app.answers.empty()
    app.back()                                   # in the lesson: asks first
    assert app.answers.empty() and "Esc again" in app.note
    now[0] += 5
    app.back()                                   # too late: asks again
    assert app.answers.empty()
    now[0] += 1
    app.back()
    assert app.answers.get_nowait() == ":q"


def test_yes_no_questions_show_y_and_n_and_say_what_enter_does():
    app = tui.StudyApp(input=create_pipe_input(), output=Screen(120, 24))
    app.section("finish")
    app.prompt = Prompt("Add the cards? [y/N] ", "Add the cards?", YES_NO)
    assert text(app._bar_rows()[0]) == "y yes · n/Enter no"
    keys = {f[1]: f[2] for f in app._bar_rows()[0] if len(f) == 3}
    assert {"y", "n", "Enter"} <= set(keys)
    for typed, does in (("y", "yes"), ("YES", "yes"), ("n", "no"), ("no", "no"), ("maybe", "no")):
        app.buffer.text = typed
        assert text(app._bar_rows()[0]).startswith(f"Enter {does}"), typed


def test_keys_typing_and_the_mouse_count_as_being_there_and_clear_the_sleep_notice():
    app = tui.StudyApp(input=create_pipe_input(), output=Screen(120, 24))
    app.section("practice")
    app.active_at = 0
    app.notice("⏰ Still there?")
    assert app.note.startswith("⏰") and "Any key keeps going" in app.note
    app.buffer.text = "B"
    assert app.active_at > 0 and app.note.startswith("👋 Welcome back")


def test_ignore_at_the_last_screen_then_enter_closes():
    import threading
    app = tui.StudyApp(input=create_pipe_input(), output=Screen(120, 24))
    app.section("finish")
    asked = []
    app.on_ignore = lambda inp, out: asked.append(1)
    thread = threading.Thread(target=app._ask_to_close, daemon=True)
    thread.start()
    app.answers.put(":ignore")
    app.answers.put("")
    thread.join(2)
    assert not thread.is_alive() and asked == [1] and (":ignore", "leave a part's time out") in app.prompt.actions


def test_tabs_and_keys_can_be_clicked():
    from prompt_toolkit.mouse_events import MouseEventType as M
    app = tui.StudyApp(input=create_pipe_input(), output=Screen(120, 24))
    app.section("reading")
    app.out("text")
    app.section("practice")
    app.prompt = Prompt("Say it", "Say it", [("Enter", "skip"), ("!", "bad item"), STOP])
    tab = next(f for f in app._tabs() if len(f) == 3 and "📖" in f[1])
    tab[2](mouse(M.MOUSE_UP, 0, 0))
    assert app.viewed is app.sections["reading"]
    keys = {f[1]: f[2] for row in app._bar_rows() for f in row if len(f) == 3}
    assert {"Esc", "^P", "^N", "^Y", "↑", "↓"} <= set(keys) and "^P/^N" not in keys
    keys["Esc"](mouse(M.MOUSE_UP, 0, 0))
    assert app.viewed is app.current
    keys = {f[1]: f[2] for row in app._bar_rows() for f in row if len(f) == 3}
    keys["!"](mouse(M.MOUSE_DOWN, 0, 0))
    assert app.answers.empty()                                  # only on release
    keys["!"](mouse(M.MOUSE_UP, 0, 0))
    assert app.answers.get_nowait() == "!"


def test_copy_sends_the_section_to_the_terminal_clipboard():
    def lesson(app):
        app.out("你好 test")
        app.inp(ASK)

    def user(app, press, answer):
        until(lambda: app.prompt)
        press(CTRL_Y, lambda: app.note)
        data = app.app.output.raw.split("\x1b]52;c;")[1].split("\x07")[0]
        assert base64.b64decode(data).decode() == "你好 test"
        answer("")
    drive(lesson, user)


def test_ctrl_c_stops_like_q_and_takes_the_default_elsewhere():
    got = []

    def lesson(app):
        got.append(app.inp(ASK))
        got.append(app.inp(Prompt("Sure? [y/N] ", "Sure?", YES_NO)))

    def user(app, press, answer):
        for n in (1, 2):
            until(lambda: app.prompt)
            press(CTRL_C, lambda: len(app.sent) == n)
    drive(lesson, user)
    assert got == [":q", ""]


def test_ctrl_c_while_busy_stops_at_the_next_question_and_twice_leaves():
    got, go = [], threading.Event()

    def lesson(app):
        go.wait(5)
        got.append(app.inp(ASK))

    def once(app, press, answer):
        until(lambda: app.app.is_running)
        press(CTRL_C, lambda: app.stopping)
        go.set()
    drive(lesson, once)
    assert got == [":q"]
    go.clear()

    def twice(app, press, answer):
        until(lambda: app.app.is_running)
        press(CTRL_C, lambda: app.stopping)
        press(CTRL_C, lambda: app.error)
    raised = drive(lesson, twice)[2]
    go.set()
    assert isinstance(raised, KeyboardInterrupt)


def test_enter_while_busy_sends_nothing():
    got, go = [], threading.Event()

    def lesson(app):
        go.wait(5)
        got.append(app.inp(ASK))

    def user(app, press, answer):
        until(lambda: app.app.is_running)
        press("x" + ENTER, lambda: app.buffer.text == "x")
        go.set()
        answer("y")
    drive(lesson, user)
    assert got == ["xy"]


def test_a_crash_or_exit_still_prints_the_lesson():
    for error in (ValueError("boom"), SystemExit("no Anki")):
        def lesson(app):
            app.out("so far")
            print("stray print")
            raise error
        before = sys.stdout
        app, printed, raised = drive(lesson, lambda *_: None)
        assert raised is error and "so far" in printed and "stray print" in printed and sys.stdout is before


def test_whole_lesson_on_a_small_and_a_normal_screen():
    for columns, rows in ((40, 16), (110, 36)):
        with tempfile.TemporaryDirectory() as d:
            day, words, ex = tf.setup(d)
            warm = {"items": [{**tw.TR, "warmup": "x"}], "waiting": 0, "warnings": []}

            def lesson(app):
                return f.run_lesson(day, 9, "2026-12-19", words, tf.cards(), ex, anki=tf.ta.FakeAnki(), deck_words=lambda: [],
                                    mark_done=lambda ids: None, log_path=Path(d) / "l.json", llm=None, inp=app.inp,
                                    out=app.out, screen=app, warmup=warm)

            def user(app, press, answer):
                while not (app.last_prompt and app.last_prompt == "Press Enter to close"):
                    answer("")
                    until(lambda: app.prompt is not None)
            app, printed, raised = drive(lesson, user, columns, rows)
            assert raised is None and app.result["finished"]
            seen = [k for k, s in app.sections.items() if s.lines]
            assert seen == ["intro", "warmup", "reading", "words", "practice", "finish", "anki"], seen
            assert "Press Enter to start" in printed and app.progress is None
            assert all("Enter skips" not in line for s in app.sections.values() for line in s.lines)


def looks(line):
    """{style: the text drawn in it} for one line."""
    line, got = tui.clean(line), {}
    for style, piece in tui.join(line, tui.paint(line)):
        got[style.removeprefix("class:")] = got.get(style.removeprefix("class:"), "") + tui.original(piece)
    return got


def test_line_colours():
    assert looks("   ✅ Correct") == {"good": "   ✅ Correct"} and looks("   ▶ 好 A：") == {"": "   ", "mark": "▶ 好 A："}
    assert looks("   ❌ Answer: 对，好。") == {"bad": "   ❌ Answer: ", "right": "对，好。"}
    assert looks("      More natural: 好。")["right"] == "好。" and looks("   ⏭️ Skipped. Answer: 好")["right"] == "好"
    assert looks("   🧐 Not accepted: use 就 here")["word"] == "就"
    assert looks("✏️ 2/4 · Fill in") == {"title": "✏️  · Fill in", "count": "2/4"}
    assert looks("   我需要____（cáiliào）。") == {"": "   我需要（）。", "blank": "____", "pinyin": "cáiliào"}
    assert looks("🆕 1/4   随着   suí zhe")["pinyin"] == "suí zhe"
    assert looks("   (I need it.)") == {"": "   ", "quiet": "(I need it.)"}
    assert looks("     A. 去图书馆") == {"": "     . 去图书馆", "key": "A"}
    assert looks("   材料  cáiliào  noun") == {"": "       noun", "word": "材料", "pinyin": "cáiliào"}
    assert looks("他在____练习。") == {"": "他在练习。", "blank": "____"} and looks("") == {}
    first, second = (next(k for k in looks(x) if k) for x in ("   白家月：你好", "   陈天中：你好"))
    assert first != second and first.startswith("who") and looks("   白家月：再见")[first] == "白家月："


def test_a_speaker_keeps_their_colour_in_the_questions():
    tui.SPEAKERS.clear()
    a, b = (next(k for k in looks(x) if k.startswith("who")) for x in ("   A：你每天怎么出行？", "   B：我骑电动车。"))
    assert looks("   B为什么喜欢骑电动车？")[b] == "B" and looks("   A和B说什么？") == {"": "   和说什么？", a: "A", b: "B"}
    assert "who" not in "".join(looks("     B. 不用充电")) and "who" not in "".join(looks("   (A bus, B a bike.)"))
    looks("   王静：你好")
    assert looks("   王静为什么高兴？")[next(k for k in looks("   王静：再见") if k.startswith("who"))] == "王静"
    tui.SPEAKERS.clear()


def test_colours_survive_wrapping_and_titles_fill_the_row():
    app = tui.StudyApp(DummyInput(), Screen(20, 24))
    app.section("reading")
    app.out("📖  Reading\n   我明天想去图书馆学习____（hànyǔ）。")
    rows = [app.body.create_content(20, 10).get_line(i) for i in range(3)]
    assert rows[0][0][0] == "class:section.reading" and tui.get_cwidth(text(rows[0])) == 20
    assert all(tui.get_cwidth(text(r)) <= 20 for r in rows)
    assert ("class:blank", "____") in rows[1] + rows[2] and ("class:pinyin", "hànyǔ") in rows[2]


def test_stop_shows_both_keys_and_late_time_stands_out():
    app = tui.StudyApp(DummyInput(), Screen())
    app.prompt = ASK
    assert "Esc Esc, ^C or :q stop" in text(app._bar_rows()[0])
    now = 0.0
    app.clock = lambda: now
    app.entered = now
    app.plan({"warmup": 6}, 55)
    app.section("warmup")
    app.clock = lambda: now + 6.5 * 60
    assert ("class:tabs", "6/6 min") in app._tabs()
    app.clock = lambda: now + 8 * 60
    assert ("class:tab.late", "8/6 min") in app._tabs()


def written_by(go):
    """A Generation whose reading is ready once the event `go` is set, and whose words are never reached before."""
    material = g.Generation()

    def reading(out):
        out("[T1] dialogue ...")
        go.wait(5)
        return "the text", []
    material.add("reading", "📖", "Reading", reading, 2)
    material.add("words", "🆕", "New words", lambda out: ("cards", []), 3)
    return material


def test_loading_screen_shows_progress_and_does_not_count_as_study_time():
    go, now = threading.Event(), [0.0]
    material = written_by(go)

    def lesson(app):
        app.clock = lambda: now[0]
        app.plan({"reading": 6}, 55)
        app.section("reading")
        app.loading(material.jobs["reading"])
        material.wait("reading")
        app.loading(None)
        app.out("here it is")
        app.inp(ASK)

    def user(app, press, answer):
        until(lambda: app.waiting and material.log)
        now[0] = 600
        assert app.on_screen() is app.material_view and "still writing this section (0/2)" in app._busy_text()
        assert "⏳ 0/5" in text(app._tabs()) and app._times() == ("0/6 min", "total 0/55")
        go.set()
        until(lambda: app.prompt)
        assert app.on_screen() is app.current and app._times() == ("0/6 min", "total 0/55")
        answer("")
    drive(lesson, user, material=material.start())


def test_tab_opens_and_closes_the_overview_anywhere():
    go = threading.Event()
    material, got = written_by(go), []

    def lesson(app):
        app.out("hello")
        got.append(app.inp(ASK))

    def user(app, press, answer):
        until(lambda: app.prompt and material.log)
        assert "Tab" in text(app._bar_rows()[-1]) or "Tab" in text(app._bar_rows()[-2])
        press("ab\t", lambda: app.viewed is app.material_view)
        shown = app.section_text()
        assert "📦  Lesson material   being written" in shown and "⏳ Reading" in shown and "[T1] dialogue ..." in shown
        assert "waiting" in shown and "Tab or Esc" in text(app._ask_rows())
        press("\t", lambda: app.viewed is app.current)
        press("\t", lambda: app.viewed is app.material_view)
        press(CTRL_P, lambda: app.viewed is app.current)
        press("\t", lambda: app.viewed is app.material_view)
        press(ENTER, lambda: app.viewed is app.current)
        go.set()
        until(lambda: not material.busy())
        assert "⏳" not in text(app._tabs()) and "all written" in "\n".join(app.material_view.content())
        answer("c")
    drive(lesson, user, material=material.start())
    assert got == ["abc"]


def test_ctrl_c_gets_out_of_the_loading_screen():
    go = threading.Event()
    material, asked = written_by(go), []

    def lesson(app):
        with tempfile.TemporaryDirectory() as d:
            day, *_ = tf.setup(d)
            return f.run_lesson(day, 9, "2026-12-19", None, {}, None, anki=tf.ta.FakeAnki(), deck_words=lambda: [],
                                mark_done=asked.append, log_path=Path(d) / "l.json", llm=None, inp=app.inp, out=app.out,
                                screen=app, material=material, warmup_items=0)

    def user(app, press, answer):
        answer("")  # the intro
        until(lambda: app.waiting)
        press(CTRL_C, lambda: app.prompt is not None)
        assert "You stopped early" in app.prompt
        answer("n")
    app, printed, raised = drive(lesson, user, material=material.start())
    go.set()
    assert raised is None and not app.result["finished"] and asked == [] and "incomplete" not in printed


def test_plain_mode_without_a_terminal_or_when_asked():
    assert a.full_screen(plain=True) is None
    with contextlib.redirect_stdout(io.StringIO()):
        assert a.full_screen() is None


def test_a_speaker_named_above_the_dialogue_has_their_colour():
    scene = "在餐厅里，白家月和安妮聚餐。"
    tui.SPEAKERS.clear()
    assert set(tui.paint(scene)[5:8]) == {"class:name"}           # nobody has spoken yet: grey
    tui.know_speakers(["安妮", "白家月"])
    styles = tui.paint(scene)
    assert set(styles[5:8]) == {"class:who1"} and set(styles[9:11]) == {"class:who0"}
    assert tui.paint("   安妮：你好。")[3] == "class:who0"
    tui.SPEAKERS.clear()

if __name__ == "__main__":
    names = [n for n in list(globals()) if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} passed")
