"""The lesson as a Telegram chat: a third screen next to the full-screen app and plain mode.

Like the app, it gives the lesson `inp`, `out`, `plan`, `section`, `emphasise` and `loading`, so the
lesson itself does not change. Lines are gathered and sent as one message each time the lesson waits
for an answer (or moves to a new section). The keys a prompt lists become buttons under that message.
Only the owner's chat is answered.

`Telegram` is a thin client for the bot API (plain HTTPS with requests; the bot asks for new messages,
so nothing is opened to the internet). The bot's token and its owner's chat id live in CONFIG, which is
never committed.
"""
import html
import json
import queue
import re
import sys
import threading
import time
from itertools import groupby
from pathlib import Path

import names
import requests
from prompts import ASLEEP, GONE, STOP, Prompt
from tui import CHOICE, Capture, _paint
from tutor import question, still_open

CONFIG = Path.home() / ".config" / "anki_mandarin" / "telegram.json"
LIMIT = 4000                 # Telegram takes at most 4096 characters a message
RULE = re.compile(r"^\s*[━─=\-]{6,}\s*$")
TAGS = {"class:title": "b", "class:word": "b", "class:key": "b", "class:right": "u", "class:pinyin": "i",
        "class:blank": "code", "class:pattern": "u", "class:mark": "code"}
TYPED = {"word", "?word"}    # keys that are typed, not pressed: no button
ICONS = {"b": "⏸️", "p": "☕"}          # keys whose button shows an icon instead of the key
OVER = "That question is over."
COMMANDS = [("lesson", "start or continue today's lesson"), ("stop", "stop the lesson, like :q"),
            ("ignore", "don't count a part's time (you were interrupted)"),
            ("restart", "start the lesson again, same material"), ("redo", "start the lesson again, all written anew"),
            ("help", "how to answer, and the commands")]


def help_lines():
    """The help page for the chat: how to answer, then the bot's commands."""
    import help as help_page  # noqa: PLC0415
    page = help_page.lines()
    return page + ["", "Telegram"] + [f"   /{name}  {what}" for name, what in COMMANDS] + [
        "   Buttons under a question are its keys; typing works too.",
        "   /lesson --restart (or another ai_lesson.py flag) passes it on."]


class TelegramError(Exception):
    pass


def ipv4_only():
    """Connect over IPv4 only, in this process. requests tries an IPv6 address first and does not fall
    back quickly; Telegram's IPv6 address does not answer from some networks (this one), so every call
    hung until it timed out. Ollama and AnkiConnect listen on 127.0.0.1, so they are not affected."""
    import socket  # noqa: PLC0415

    import urllib3.util.connection as connection  # noqa: PLC0415
    connection.allowed_gai_family = lambda: socket.AF_INET


def load_config(path=CONFIG):
    """{"token": ..., "owner": chat id or None}. Exits with a hint when the file is missing."""
    try:
        config = json.loads(Path(path).read_text())
    except FileNotFoundError:
        sys.exit(f"No Telegram settings: put {{\"token\": \"...\"}} in {path} (chmod 600).")
    return {"token": config["token"], "owner": config.get("owner")}


class Telegram:
    """The bot API: telegram(method, **params) returns the result, or raises TelegramError."""

    def __init__(self, token, post=requests.post, sleep=time.sleep):
        self.url, self.post, self.sleep = f"https://api.telegram.org/bot{token}/", post, sleep

    def __call__(self, method, **params):
        for wait in (2, 4, 8, None):
            try:
                reply = self.post(self.url + method, json=params, timeout=(10, params.get("timeout", 0) + 15)).json()
                break
            except (requests.RequestException, ValueError):
                if wait is None:
                    raise
                self.sleep(wait)
        if not reply.get("ok"):
            raise TelegramError(reply.get("description", "no reason given"))
        return reply["result"]


def tag(style):
    return "b" if style.startswith("class:who") else TAGS.get(style, "")


def to_html(line, emphasis=None):
    """One lesson line as Telegram HTML: the app's colours become bold, italics, underline and code.
    The indent goes, as a phone screen is narrow."""
    line = line.rstrip()
    styles = _paint(line, names.pattern(), emphasis)
    indent = len(line) - len(line.lstrip(" "))
    pieces = []
    for name, group in groupby(zip(styles[indent:], line[indent:]), key=lambda pair: tag(pair[0])):
        text = html.escape("".join(char for _, char in group), quote=False)
        pieces.append(f"<{name}>{text}</{name}>" if name and text.strip() else text)
    return "".join(pieces)


def plain(text):
    """Telegram HTML back to plain text, if Telegram refuses the HTML."""
    return html.unescape(re.sub(r"</?\w+>", "", text))


def chunks(lines, limit=LIMIT):
    """Messages of at most `limit` characters, broken between lines (every tag closes on its line)."""
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")
    out, size = [[]], 0
    for line in text.split("\n"):
        if out[-1] and size + len(line) + 1 > limit:
            out.append([])
            size = 0
        out[-1].append(line[:limit])
        size += len(line) + 1
    return ["\n".join(chunk) for chunk in out if "".join(chunk).strip()]


def choices_in(lines):
    """The choices (A. B. ... or 1. 2. ...) of the last block of them, the one just above the question.
    Numbered lines further up, such as a grammar point's examples, are not choices."""
    block = []
    for line in reversed(lines):
        if (m := CHOICE.match(line)):
            block.append(m.group(1))
        elif block and line.strip():
            break
    return list(dict.fromkeys(reversed(block)))


def choices_for(actions, lines, earlier=()):
    """A prompt's choices: none at a pause ("Press Enter"). `earlier` are the choices of the question
    before, for a multiple-choice question asked again after a lookup (they are in an earlier message)."""
    if ("Enter", "continue") in actions:
        return []
    return choices_in(lines) or (list(earlier) if ("word", "look up") in actions else [])


def buttons(actions, choices=()):
    """Inline keyboard rows for a prompt: its choices, then its keys."""
    rows = [[(choice, choice) for choice in choices]] if choices else []
    keys = []
    for key, what in actions:
        if key in TYPED:
            continue
        first = key.split("/")[0]
        if (key, what) == STOP:
            keys.append(("⏹ stop", ":q"))
        elif first == "Enter":
            keys.append((f"⏎ {what}", ""))
        elif first in ICONS:
            keys.append((f"{ICONS[first]} {what}", first))
        else:
            keys.append((f"{first} · {what}", first))
    rows += [keys[i:i + 3] for i in range(0, len(keys), 3)]
    return [[{"text": label, "callback_data": "k:" + data} for label, data in row] for row in rows]


class Chat:
    """The screen the lesson talks to, in a Telegram chat. `receive(update)` is fed by the poller."""

    def __init__(self, telegram, owner, typing_every=4.0):
        self.telegram, self.owner, self.typing_every = telegram, owner, typing_every
        self.exercise_open = False        # a question waits for its answer: the tutor gives hints
        self.lines, self.raw = [], []     # waiting to be sent: as HTML, and as the lesson wrote them
        self.answers = queue.Queue()
        self.asking = None                # the message id of the question being asked
        self.waiting = False
        self.stopping = False
        self.key, self.emphasis = None, None
        self.plan_minutes, self.session_minutes = {}, 0
        self.transcript = []
        self.commands = {}                # "/name": function(arguments), set by the bot
        self.presses = {}                 # "prefix:": function(rest of the button's data, message id), set by the bot
        self.tutor = None                 # answers ??questions
        self.choices = []                 # the last question's choices, for asking it again after a lookup
        self.slept = False                # the sleep timer (or Stop the lesson) ended the lesson
        self.active_at = time.time()      # your last message or button: the lesson's sleep timer watches it
        self.notices = []                 # sleep timer notices whose buttons are still there
        self.busy = threading.Event()     # set while the lesson works on an answer: "typing..."
        self.lock = threading.Lock()

    # -- what the lesson calls, from its own thread
    def out(self, text=""):
        self.transcript.append(str(text))
        self.exercise_open = still_open(text, self.exercise_open)
        for line in getattr(text, "short", str(text)).split("\n"):
            self.add(line)

    def inp(self, prompt=""):
        prompt = prompt if isinstance(prompt, Prompt) else Prompt(prompt, prompt.strip())
        if self.stopping and STOP in prompt.actions:
            self.stopping = False
            return ":q"
        while True:
            for line in prompt.short.split("\n"):
                self.add(line)
            self.choices = choices_for(prompt.actions, self.raw, self.choices)
            self.asking = self.flush(buttons(prompt.actions, self.choices) or None, prompt=prompt.short)
            self.waiting = True
            answer = self.answers.get()
            self.waiting = False
            if answer in (ASLEEP, GONE):
                self.slept = True
                self.close_keyboard()
                self.clear_notices("💤 Lesson stopped" if answer == ASLEEP else "⏹ Lesson stopped")
                return answer
            self.transcript.append(prompt + answer)
            asked = question(answer)
            if answer.strip() in (":help", "/help"):
                self.send_lines(help_lines())
            elif asked and self.tutor:
                self.typing()
                self.send_lines(["🦉 " + self.tutor.ask(asked, "\n".join(self.transcript[-30:]), self.key,
                                                    open_question=self.exercise_open)])
            else:
                self.typing()
                return answer

    # -- what the bot calls
    def attach(self, tutor):
        """Ready for a new lesson, with this tutor. Returns the chat, as the lesson's screen."""
        self.tutor, self.key, self.emphasis, self.stopping, self.transcript = tutor, None, None, False, []
        self.slept = False
        self.lines, self.raw = [], []
        return self

    def run(self, lesson):
        """Run lesson(self). A stray print goes to the chat."""
        stdout = sys.stdout
        sys.stdout = Capture(self.out)
        try:
            return lesson(self)
        finally:
            sys.stdout = stdout
            self.flush()

    def send_lines(self, lines):
        for part in chunks([to_html(line) for line in lines]):
            self.send(part)

    def plan(self, minutes, session_minutes):
        self.plan_minutes, self.session_minutes = dict(minutes), session_minutes

    def section(self, key):
        """A new section starts a new message."""
        if key != self.key:
            self.flush()
            self.key = key

    def notice(self, text):
        """The sleep timer's warning, with a button to keep going and one to stop the lesson."""
        keyboard = [[{"text": "👋 I'm here", "callback_data": "w:here"}, {"text": "⏹ Stop the lesson", "callback_data": "w:gone"}]]
        self.notices.append(self.send(html.escape(text, quote=False), {"inline_keyboard": keyboard}))

    def clear_notices(self, chosen=None):
        for message in self.notices:
            markup = {"inline_keyboard": [[{"text": chosen, "callback_data": "done"}]]} if chosen else {"inline_keyboard": []}
            try:
                self.telegram("editMessageReplyMarkup", chat_id=self.owner, message_id=message, reply_markup=markup)
            except TelegramError:
                pass
            chosen = None
        self.notices = []

    def emphasise(self, fragments):
        found = sorted(fragments, key=len, reverse=True)
        self.emphasis = re.compile("|".join(map(re.escape, found))) if found else None

    def loading(self, job):
        if job:
            self.add(f"⏳ Qwen is still writing {job.emoji} {job.title}. One moment...")
            self.flush()
            self.typing()

    # -- sending
    def add(self, line):
        if RULE.match(line):
            return
        self.raw.append(line)
        self.lines.append(to_html(line, self.emphasis if self.key == "grammar" else None))

    def flush(self, keyboard=None, prompt=""):
        """Send what is waiting; the keyboard goes under the last message. Returns its message id."""
        lines, self.lines, self.raw = self.lines, [], []
        parts = chunks(lines) or ([html.escape(prompt or "⏎")] if keyboard else [])
        sent = None
        for n, part in enumerate(parts):
            markup = {"inline_keyboard": keyboard} if keyboard and n == len(parts) - 1 else None
            sent = self.send(part, markup)
        if parts:
            self.busy.clear()
        return sent

    def send(self, text, markup=None):
        params = {"chat_id": self.owner, "text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}}
        if markup:
            params["reply_markup"] = markup
        with self.lock:
            try:
                return self.telegram("sendMessage", **params)["message_id"]
            except TelegramError as e:
                if "parse" not in str(e).lower():
                    raise
                params.pop("parse_mode")
                params["text"] = plain(text)
                return self.telegram("sendMessage", **params)["message_id"]

    def typing(self):
        """Show "typing..." until the next message goes out."""
        if self.busy.is_set():
            return
        self.busy.set()

        def keep():
            for _ in range(60):
                if not self.busy.is_set():
                    return
                try:
                    self.telegram("sendChatAction", chat_id=self.owner, action="typing")
                except Exception:  # noqa: BLE001 (only a nicety)
                    return
                time.sleep(self.typing_every)
        threading.Thread(target=keep, daemon=True).start()

    # -- what arrives, from the poller's thread
    def receive(self, update):
        if "callback_query" in update:
            return self.pressed(update["callback_query"])
        message = update.get("message") or {}
        chat = message.get("chat", {}).get("id")
        text = message.get("text")
        if chat is None or text is None:
            return
        if chat == self.owner:
            self.active_at = time.time()
            self.clear_notices()
        if chat != self.owner:
            hint = (f"\nTo make it yours, run on the computer: python scripts/study/telegram_bot.py --owner {chat}"
                    if self.owner is None else "")
            self.telegram("sendMessage", chat_id=chat, text=f"This bot is private. (Your chat id is {chat}.){hint}")
            return
        command, _, rest = text.partition(" ")
        if command.startswith("/") and command.split("@")[0] in self.commands:
            return self.commands[command.split("@")[0]](rest.strip())
        if not self.waiting:
            self.send("⏳ One moment: no question is waiting for an answer yet.")
            return
        self.close_keyboard()
        self.answers.put(text)

    def pressed(self, query):
        chat = query.get("message", {}).get("chat", {}).get("id")
        message = query.get("message", {}).get("message_id")
        data = query.get("data", "")
        handler = next((fn for prefix, fn in self.presses.items() if data.startswith(prefix)), None)
        if chat == self.owner and handler:
            self.telegram("answerCallbackQuery", callback_query_id=query["id"])
            handler(data.split(":", 1)[1], query.get("message", {}).get("message_id"))
            return
        if chat == self.owner and data.startswith("w:"):
            self.active_at = time.time()
            gone = data == "w:gone" and self.waiting
            self.telegram("answerCallbackQuery", callback_query_id=query["id"])
            if not self.notices:
                return  # an old notice: nothing waits on it
            self.clear_notices("⏹ Lesson stopped" if gone else "👋 I'm here")
            if gone:
                self.close_keyboard()
                self.answers.put(GONE)
            elif self.waiting:
                from lesson_flow import welcome_back  # noqa: PLC0415
                self.send(html.escape(welcome_back() + " Your question is above ⬆️", quote=False))
            return
        if chat == self.owner:
            self.active_at = time.time()
        if chat != self.owner or not data.startswith("k:"):
            self.telegram("answerCallbackQuery", callback_query_id=query["id"])
            return
        if not self.waiting or message != self.asking:
            self.telegram("answerCallbackQuery", callback_query_id=query["id"], text=OVER)
            return
        label = next((b["text"] for row in query["message"].get("reply_markup", {}).get("inline_keyboard", [])
                      for b in row if b.get("callback_data") == data), data[2:])
        self.telegram("answerCallbackQuery", callback_query_id=query["id"])
        self.close_keyboard(f"▶ {label}")
        self.answers.put(data[2:])

    def close_keyboard(self, chosen=None):
        """The question's buttons go once it is answered; a pressed one stays as a record."""
        if self.asking is None:
            return
        markup = {"inline_keyboard": [[{"text": chosen, "callback_data": "done"}]]} if chosen else {"inline_keyboard": []}
        try:
            self.telegram("editMessageReplyMarkup", chat_id=self.owner, message_id=self.asking, reply_markup=markup)
        except TelegramError:
            pass  # too old, or already gone: nothing to tidy
        self.asking = None

    def poll(self, stop=lambda: False):
        """Ask Telegram for new messages until stop() is true, and hand each to receive."""
        offset = None
        while not stop():
            try:
                updates = self.telegram("getUpdates", offset=offset, timeout=50, allowed_updates=["message", "callback_query"])
            except (TelegramError, requests.RequestException) as e:
                print(f"Telegram: {e}", file=sys.stderr)
                time.sleep(5)
                continue
            for update in updates:
                offset = update["update_id"] + 1
                try:
                    self.receive(update)
                except Exception as e:  # noqa: BLE001 (one bad update must not stop the bot)
                    print(f"Telegram update {update['update_id']}: {e!r}", file=sys.stderr)
