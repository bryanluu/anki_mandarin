"""Offline tests for the Telegram chat screen, with a fake Telegram. Run: python tests/test_telegram_chat.py"""
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "study"))
import telegram_bot as tb  # noqa: E402
import telegram_chat as tc  # noqa: E402
from prompts import STOP, YES_NO, Prompt  # noqa: E402

OWNER = 42


class Fake:
    """Records calls; sendMessage returns increasing message ids."""

    def __init__(self, refuse_html=False):
        self.calls, self.next_id, self.refuse_html = [], 100, refuse_html

    def __call__(self, method, **params):
        self.calls.append((method, params))
        if method == "sendMessage":
            if self.refuse_html and params.get("parse_mode"):
                raise tc.TelegramError("Bad Request: can't parse entities")
            self.next_id += 1
            return {"message_id": self.next_id}
        return True

    def sent(self):
        return [p for m, p in self.calls if m == "sendMessage"]


def text_message(text, chat=OWNER):
    return {"update_id": 1, "message": {"chat": {"id": chat}, "text": text}}


def press(chat, message, data, keyboard=()):
    return {"update_id": 2, "callback_query": {"id": "q1", "data": data, "message": {
        "chat": {"id": chat}, "message_id": message, "reply_markup": {"inline_keyboard": list(keyboard)}}}}


def ask(chat, prompt):
    """Run chat.inp(prompt) in a thread, as the lesson does. Returns (thread, result list)."""
    got = []
    thread = threading.Thread(target=lambda: got.append(chat.inp(prompt)), daemon=True)
    thread.start()
    for _ in range(200):
        if chat.waiting:
            break
        time.sleep(0.01)
    return thread, got


def test_lines_become_telegram_html():
    assert tc.to_html("   A. 因为 <3") == "<b>A</b>. 因为 &lt;3"
    assert tc.to_html("📖  Reading 1/2").startswith("<b>📖")
    assert "<i>jiǎng xué jīn</i>" in tc.to_html("   奖学金   jiǎng xué jīn")
    assert "<code>____</code>" in tc.to_html("   我 ____ 去。")
    assert tc.plain("<b>A</b>. 因为 &lt;3") == "A. 因为 <3"


def test_long_text_is_split_between_lines():
    lines = [f"line {n} " + "字" * 50 for n in range(200)]
    parts = tc.chunks(lines, limit=1000)
    assert len(parts) > 5 and all(len(p) <= 1000 for p in parts)
    assert "\n".join(parts) == "\n".join(lines)


def test_buttons_come_from_the_prompts_keys_and_the_choices():
    rows = tc.buttons([("Enter", "skip"), ("word", "look up"), ("!", "bad item"), STOP], ["A", "B"])
    flat = [(b["text"], b["callback_data"]) for row in rows for b in row]
    assert flat[:2] == [("A", "k:A"), ("B", "k:B")]
    assert ("⏎ skip", "k:") in flat and ("! · bad item", "k:!") in flat and ("⏹ stop", "k::q") in flat
    assert not any("look up" in label for label, _ in flat)
    yes_no = [(b["text"], b["callback_data"]) for row in tc.buttons(YES_NO) for b in row]
    assert yes_no == [("y · yes", "k:y"), ("n · no", "k:n")]


def test_choices_are_the_block_above_the_question_and_never_at_a_pause():
    mcq = [("Enter", "skip"), ("word", "look up"), ("!", "bad item"), STOP]
    grammar = ["📐 甚至", "   1. 在中国网购……", "   2. 高铁速度真快……", "   • tip"]
    assert tc.choices_for([("Enter", "continue"), STOP], grammar + ["   1. one", "Press Enter for practice"]) == []
    lines = grammar + ["", "🧠 1/1 · Comprehension", "   为什么？", "   A. 一", "   B. 二", "   C. 三", "   Letter (A-D)"]
    assert tc.choices_for(mcq, lines) == ["A", "B", "C"]
    assert tc.choices_for(mcq, ["🔎 陌生   mò shēng", "↩️ Back to the question: Letter (A-D)"], ["A", "B"]) == ["A", "B"]
    assert tc.choices_for([("Enter", "skip"), ("?word", "look up"), STOP], ["↩️ Back"], ["A", "B"]) == []


def test_lines_wait_and_go_out_with_the_question_and_its_buttons():
    fake = Fake()
    chat = tc.Chat(fake, OWNER, typing_every=0.01)
    chat.section("reading")
    chat.out("📖  Reading 1/1\n━━━━━━━━━━━━━━━━\n   小王：你好！")
    assert fake.sent() == []
    thread, got = ask(chat, Prompt("   Which?\n   ▶ ", "Which?", [("Enter", "skip"), STOP]))
    (message,) = fake.sent()
    assert "Reading" in message["text"] and "你好" in message["text"] and "Which?" in message["text"]
    assert "━" not in message["text"] and message["parse_mode"] == "HTML"
    assert message["reply_markup"]["inline_keyboard"]
    chat.receive(text_message("是的"))
    thread.join(1)
    assert got == ["是的"]
    assert ("editMessageReplyMarkup", {"chat_id": OWNER, "message_id": 101, "reply_markup": {"inline_keyboard": []}}) in fake.calls
    time.sleep(0.05)
    assert any(m == "sendChatAction" for m, _ in fake.calls)   # typing... while it is checked
    chat.out("✅ Right")
    chat.section("words")                                      # a new section sends what waits
    assert "Right" in fake.sent()[-1]["text"] and not chat.busy.is_set()


def test_a_pressed_button_answers_and_stays_as_a_record():
    fake = Fake()
    chat = tc.Chat(fake, OWNER)
    thread, got = ask(chat, Prompt("Add the cards? [y/N] ", "Add the cards?", YES_NO))
    keyboard = fake.sent()[-1]["reply_markup"]["inline_keyboard"]
    chat.receive(press(OWNER, 999, "k:y", keyboard))               # an old message's button
    assert ("answerCallbackQuery", {"callback_query_id": "q1", "text": tc.OVER}) in fake.calls and not got
    chat.receive(press(OWNER, 101, "k:y", keyboard))
    thread.join(1)
    assert got == ["y"]
    edit = [p for m, p in fake.calls if m == "editMessageReplyMarkup"][-1]
    assert edit["reply_markup"]["inline_keyboard"][0][0]["text"] == "▶ y · yes"
    thread, got = ask(chat, Prompt("Sure?", "Sure?", [("Enter", "skip")]))
    chat.receive(press(OWNER, 102, "k:", []))                      # ⏎ skip sends nothing typed
    thread.join(1)
    assert got == [""]


def test_only_the_owner_is_answered():
    fake = Fake()
    chat = tc.Chat(fake, OWNER)
    thread, got = ask(chat, Prompt("Which?", "Which?", [("Enter", "skip")]))
    chat.receive(text_message("A", chat=7))
    assert not got and fake.calls[-1][1]["chat_id"] == 7 and "private" in fake.calls[-1][1]["text"]
    chat.receive(press(7, 101, "k:A"))
    assert not got
    chat.receive(text_message("A"))
    thread.join(1)
    assert got == ["A"]


def test_text_with_no_question_waiting_is_not_kept_and_commands_go_to_the_bot():
    fake, called = Fake(), []
    chat = tc.Chat(fake, OWNER)
    chat.commands["/help"] = called.append
    chat.receive(text_message("A"))
    assert chat.answers.empty() and "One moment" in fake.sent()[-1]["text"]
    chat.receive(text_message("/help keys"))
    chat.receive(text_message("/help@my_bot"))
    assert called == ["keys", ""]


def test_stopping_answers_the_next_question_with_q_and_bad_html_is_sent_plain():
    chat = tc.Chat(Fake(), OWNER)
    chat.stopping = True
    assert chat.inp(Prompt("Which?", "Which?", [("Enter", "skip"), STOP])) == ":q" and not chat.stopping
    fake = Fake(refuse_html=True)
    chat = tc.Chat(fake, OWNER)
    chat.out("   A. 是")
    chat.flush()
    assert fake.sent()[-1]["text"] == "A. 是" and "parse_mode" not in fake.sent()[-1]


def test_the_grammar_pattern_is_underlined_in_the_grammar_section_only():
    fake = Fake()
    chat = tc.Chat(fake, OWNER)
    chat.emphasise({"并"})
    chat.section("reading")
    chat.out("   我并不知道。")
    chat.section("grammar")
    chat.out("   我并不知道。")
    chat.flush()
    reading, grammar = (m["text"] for m in fake.sent())
    assert "<u>并</u>" not in reading and "<u>并</u>" in grammar


def test_the_client_retries_and_reports_refusals():
    replies = iter([tc.requests.ConnectionError("down"), {"ok": True, "result": {"message_id": 5}},
                    {"ok": False, "description": "Forbidden"}])

    class Reply:
        def __init__(self, data):
            self.data = data

        def json(self):
            return self.data

    def post(url, json, timeout):
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return Reply(reply)
    slept = []
    telegram = tc.Telegram("TOKEN", post=post, sleep=slept.append)
    assert telegram("sendMessage", chat_id=1, text="x") == {"message_id": 5} and slept == [2]
    try:
        telegram("sendMessage", chat_id=1, text="x")
        raise AssertionError("no error")
    except tc.TelegramError as e:
        assert "Forbidden" in str(e)



def until(condition, seconds=2):
    for _ in range(int(seconds * 100)):
        if condition():
            return True
        time.sleep(0.01)
    raise AssertionError("timed out")


class FakeTutor:
    def ask(self, asked, screen, section=None, open_question=None):
        return f"**{asked}** means and."


def test_the_tutor_and_the_help_answer_in_the_chat_and_the_question_comes_back():
    fake = Fake()
    chat = tc.Chat(fake, OWNER).attach(FakeTutor())
    thread, got = ask(chat, Prompt("Which?", "Which?", [("Enter", "skip"), STOP]))
    chat.receive(text_message("??并"))
    until(lambda: chat.waiting and len(fake.sent()) == 3)
    assert "🦉" in fake.sent()[1]["text"] and "Which?" in fake.sent()[2]["text"]
    chat.answers.put(":help")
    until(lambda: chat.waiting and len(fake.sent()) >= 5)
    assert any("/lesson" in m["text"] for m in fake.sent())
    chat.answers.put("B")
    thread.join(1)
    assert got == ["B"]


def test_lesson_stop_and_help_commands():
    fake, ran = Fake(), []

    def lesson(argv, chat):
        ran.append(argv)
        chat.attach(None)
        answer = chat.inp(Prompt("Which?", "Which?", [("Enter", "skip"), STOP]))
        if answer == ":q":
            return
        chat.out(f"You said {answer}")
    chat = tc.Chat(fake, OWNER)
    bot = tb.Bot(chat, lesson, check=lambda: True, state=lambda: "")
    chat.receive(text_message("/stop"))
    assert "No lesson" in fake.sent()[-1]["text"]
    chat.receive(text_message("/lesson --restart"))
    until(lambda: chat.waiting)
    assert ran == [["--restart"]]
    chat.receive(text_message("/lesson"))
    assert "already running" in fake.sent()[-1]["text"]
    chat.receive(text_message("/stop"))
    until(lambda: not bot.running())
    assert tb.DONE in fake.sent()[-1]["text"] and not any("You said" in m["text"] for m in fake.sent())
    chat.receive(text_message("/lesson"))
    until(lambda: chat.waiting)
    chat.receive(text_message("A"))
    until(lambda: not bot.running())
    assert "You said A" in fake.sent()[-2]["text"] and tb.DONE in fake.sent()[-1]["text"]
    for command, flag in (("/restart", "--restart"), ("/redo", "--regenerate")):
        chat.receive(text_message(command))
        until(lambda: chat.waiting)
        assert ran[-1] == [flag]
        chat.receive(text_message("/stop"))
        until(lambda: not bot.running())
    chat.receive(text_message("/help"))
    assert "/stop" in fake.sent()[-1]["text"] and "??question" in "".join(m["text"] for m in fake.sent()[-3:])


def test_a_lesson_that_cannot_go_on_says_why():
    fake = Fake()
    chat = tc.Chat(fake, OWNER)

    def lesson(argv, chat):
        print("Checking Ollama")
        sys.exit("Ollama is not running.")
    bot = tb.Bot(chat, lambda argv, chat: chat.run(lambda screen: lesson(argv, screen)), check=lambda: True, state=lambda: "")
    chat.receive(text_message("/lesson"))
    until(lambda: not bot.running())
    texts = [m["text"] for m in fake.sent()]
    assert any("Checking Ollama" in x for x in texts) and "Ollama is not running." in texts[-1]
    assert sys.stdout.__class__.__name__ != "Capture"


def test_the_owner_is_saved_to_the_settings(tmp=Path(__file__).parent / "_telegram_test.json"):
    try:
        tmp.write_text('{"token": "T"}')
        tb.main(["--owner", "42", "--config", str(tmp)])
        assert tc.load_config(tmp) == {"token": "T", "owner": 42} and oct(tmp.stat().st_mode)[-3:] == "600"
    finally:
        tmp.unlink(missing_ok=True)


def test_before_a_lesson_ollama_and_anki_are_checked_and_anki_is_opened():
    said, opened = [], []
    assert not tb.ready(said.append, ollama=lambda: False, anki=lambda: True)
    assert "Ollama isn't running" in said[-1]
    said.clear()
    assert tb.ready(said.append, ollama=lambda: True, anki=lambda: True) and not said
    answers = iter([False, False, True])                            # closed, still starting, open
    assert tb.ready(said.append, ollama=lambda: True, anki=lambda: next(answers),
                    start_anki=lambda: opened.append(1) or False, sleep=lambda s: None)
    assert opened and "without a screen" in said[0] and said[-1] == "✅ Anki is open."
    said.clear()
    assert not tb.ready(said.append, ollama=lambda: True, anki=lambda: False, start_anki=lambda: True,
                        wait=6, sleep=lambda s: None)
    assert "on the desktop" in said[0] and "didn't start" in said[-1]


def test_anki_opens_on_the_desktop_or_with_no_screen():
    calls = []
    popen = lambda command, **kw: calls.append((command, kw["env"]))  # noqa: E731
    assert tb.open_anki(on_desktop=True, popen=popen) and calls[-1][0] == ["flatpak", "run", tb.ANKI_APP]
    assert not tb.open_anki(on_desktop=False, popen=popen)
    command, env = calls[-1]
    assert "--env=QT_QPA_PLATFORM=offscreen" in command and "--env=QTWEBENGINE_DISABLE_SANDBOX=1" in command
    assert command[-1] == tb.ANKI_APP and "WAYLAND_DISPLAY" not in env and "DISPLAY" not in env


def test_a_lesson_does_not_start_when_the_checks_fail():
    fake, ran = Fake(), []
    chat = tc.Chat(fake, OWNER)
    bot = tb.Bot(chat, lambda argv, chat: ran.append(argv), check=lambda: False, state=lambda: "✅ Anki")
    chat.receive(text_message("/lesson"))
    until(lambda: not bot.running())
    assert not ran and tb.DONE not in fake.sent()[-1]["text"]
    chat.receive(text_message("/start"))
    assert "✅ Anki" in fake.sent()[-1]["text"]


def test_the_sleep_notice_has_buttons_to_keep_going_or_stop_for_now():
    fake = Fake()
    chat = tc.Chat(fake, OWNER)
    thread, got = ask(chat, Prompt("Which?", "Which?", [("Enter", "skip"), STOP]))
    chat.active_at = 0
    chat.notice("⏰ Still there?")
    keys = [b["callback_data"] for b in fake.sent()[-1]["reply_markup"]["inline_keyboard"][0]]
    assert keys == ["w:here", "w:gone"] and chat.notices == [102]
    chat.receive(press(OWNER, 102, "w:here"))
    assert chat.active_at > 0 and not chat.notices and not got and chat.waiting
    assert "Welcome back" in fake.sent()[-1]["text"] and "question is above" in fake.sent()[-1]["text"]
    chat.receive(press(OWNER, 102, "w:here"))                     # an old notice: nothing more is said
    assert "Welcome back" in fake.sent()[-1]["text"] and len(fake.sent()) == 3
    edit = [p for m, p in fake.calls if m == "editMessageReplyMarkup"][-1]
    assert edit["message_id"] == 102 and edit["reply_markup"]["inline_keyboard"][0][0]["text"] == "👋 I'm here"
    chat.notice("⏰ Still there?")
    chat.receive(press(OWNER, 103, "w:gone"))
    thread.join(1)
    assert got == [tc.GONE] and not chat.notices and chat.slept


def test_any_message_from_you_counts_as_being_there():
    chat = tc.Chat(Fake(), OWNER)
    chat.active_at = 0
    chat.receive(text_message("hello", chat=7))
    assert chat.active_at == 0
    chat.receive(text_message("A"))
    assert chat.active_at > 0


def test_after_the_sleep_timer_the_bot_says_lesson_continues():
    fake = Fake()
    chat = tc.Chat(fake, OWNER)

    def lesson(argv, chat):
        chat.attach(None)
        chat.inp(Prompt("Which?", "Which?", [("Enter", "skip"), STOP]))
    bot = tb.Bot(chat, lesson, check=lambda: True, state=lambda: "")
    chat.receive(text_message("/lesson"))
    until(lambda: chat.waiting)
    chat.answers.put(tc.ASLEEP)
    until(lambda: not bot.running())
    assert "Send /lesson to continue" in fake.sent()[-1]["text"]


def test_the_break_button_has_an_icon():
    flat = [b["text"] for row in tc.buttons([("Enter", "review finished"), ("b", "finished after a break")]) for b in row]
    assert flat == ["⏎ review finished", "⏸️ finished after a break"]
    flat = [b["text"] for row in tc.buttons([("Enter", "start the review"), ("p", "pause first")]) for b in row]
    assert flat == ["⏎ start the review", "☕ pause first"]


def test_ignore_during_a_lesson_and_after_it():
    import json as js
    import tempfile
    fake = Fake()
    chat = tc.Chat(fake, OWNER)
    got = []

    def lesson(argv, chat):
        chat.attach(None)
        got.append(chat.inp(Prompt("Which?", "Which?", [("Enter", "skip"), STOP])))
    bot = tb.Bot(chat, lesson, check=lambda: True, state=lambda: "")
    chat.receive(text_message("/lesson"))
    until(lambda: chat.waiting)
    chat.receive(text_message("/ignore"))
    until(lambda: not bot.running())
    assert got == [":ignore"]                         # the lesson's own :ignore does the rest
    with tempfile.TemporaryDirectory() as d:
        bot.logs = Path(d)
        chat.receive(text_message("/ignore"))
        assert "no lesson" in fake.sent()[-1]["text"]
        run = {"timing": {"seconds": {"reading": 600, "anki": 4140}, "ignored": ["reading"]}}
        (Path(d) / "2026-12-23.json").write_text(js.dumps({"runs": [{"items": []}, run]}))
        chat.receive(text_message("/ignore"))
        keyboard = fake.sent()[-1]["reply_markup"]["inline_keyboard"]
        assert [row[0]["text"] for row in keyboard] == ["🗂️ Anki review (69 min)"]   # reading is already left out
        chat.receive(press(OWNER, fake.next_id, keyboard[0][0]["callback_data"]))
        saved = js.loads((Path(d) / "2026-12-23.json").read_text())
        assert saved["runs"][1]["timing"]["ignored"] == ["reading", "anki"]
        assert "Anki review on 2026-12-23 won't count" in fake.sent()[-1]["text"]
        chat.receive(text_message("/ignore"))
        assert "no lesson to change" in fake.sent()[-1]["text"]
        chat.receive(text_message("/ignore 2026-12-23"))
        assert "Nothing to change in the lesson of 2026-12-23" in fake.sent()[-1]["text"]
        chat.receive(text_message("/ignore yesterday"))
        assert "YYYY-MM-DD" in fake.sent()[-1]["text"]
        older = [{"started": "2026-12-20T10:26:44", "timing": {"seconds": {"warmup": 600}}},
                 {"started": "2026-12-20T14:17:40", "timing": {"seconds": {"anki": 4140}}}]
        (Path(d) / "2026-12-20.json").write_text(js.dumps({"runs": older}))
        chat.receive(text_message("/ignore 2026-12-20"))
        labels = [row[0]["text"] for row in fake.sent()[-1]["reply_markup"]["inline_keyboard"]]
        assert labels == ["🔥 Warm-up (10 min) · 10:26", "🗂️ Anki review (69 min) · 14:17"]

if __name__ == "__main__":
    tests = [x for x in list(globals()) if x.startswith("test_")]
    for x in tests:
        globals()[x]()
    print(f"{len(tests)} passed")
