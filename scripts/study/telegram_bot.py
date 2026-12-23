"""Daily lessons from Telegram: a bot that runs ai_lesson.py in a chat with you.

Run:   python scripts/study/telegram_bot.py           (keeps running; stop with Ctrl-C)
Owner: python scripts/study/telegram_bot.py --owner ID  (once: only this chat id is answered)

In the chat: /lesson starts or continues today's lesson (flags after it go to ai_lesson.py), /stop stops
it like :q, /restart and /redo begin it again (same material, or written anew), /help shows how to answer. Settings (bot token, owner) are
in ~/.config/anki_mandarin/telegram.json, which is never committed. See telegram_chat.py.
"""
import argparse
import html
import json
import os
import shlex
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

import requests

from telegram_chat import COMMANDS, CONFIG, Chat, Telegram, TelegramError, help_lines, ipv4_only, load_config

ROOT = Path(__file__).resolve().parents[2]
LOGS = ROOT / "data" / "study_logs"

DONE = "🏁 The lesson has ended. /lesson starts or continues one."
ANKI_URL, OLLAMA_URL = "http://127.0.0.1:8765", "http://127.0.0.1:11434"
ANKI_APP = "net.ankiweb.Anki"  # the Flatpak
# Without a desktop (after a reboot, before anyone logs in) Anki runs with no screen. Its web view's sandbox
# cannot start there and crashes Anki at once, so it is turned off for that case only.
HEADLESS = ["--env=QT_QPA_PLATFORM=offscreen", "--env=QTWEBENGINE_DISABLE_SANDBOX=1",
            "--env=QTWEBENGINE_CHROMIUM_FLAGS=--no-sandbox --disable-gpu",
            "--nosocket=wayland", "--nosocket=x11", "--nosocket=fallback-x11"]


def anki_up():
    try:
        return requests.post(ANKI_URL, json={"action": "version", "version": 6}, timeout=3).json().get("result") is not None
    except (requests.RequestException, ValueError):
        return False


def ollama_up():
    try:
        return requests.get(OLLAMA_URL + "/api/tags", timeout=3).ok
    except requests.RequestException:
        return False


def desktop():
    """True when a desktop session is there to show Anki on."""
    runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    wayland = os.environ.get("WAYLAND_DISPLAY")
    return bool(wayland and Path(runtime, wayland).exists())


def open_anki(on_desktop=None, popen=subprocess.Popen):
    """Start Anki: on the desktop if there is one, else with no screen. Does not wait."""
    on_desktop = desktop() if on_desktop is None else on_desktop
    env = dict(os.environ)
    if not on_desktop:
        for name in ("DISPLAY", "WAYLAND_DISPLAY"):
            env.pop(name, None)
    command = ["flatpak", "run", *([] if on_desktop else HEADLESS), ANKI_APP]
    popen(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
          start_new_session=True)
    return on_desktop


def ready(send, anki=anki_up, ollama=ollama_up, start_anki=open_anki, wait=90, sleep=time.sleep):
    """Check that Ollama and Anki are there before a lesson, opening Anki if it is closed. Says what is
    wrong and returns False if the lesson cannot start."""
    if not ollama():
        send("⚠️ Ollama isn't running on the computer, so the lesson can't be written or checked.\n"
             "On the computer: <code>sudo systemctl start ollama</code>")
        return False
    if anki():
        return True
    on_desktop = start_anki()
    send("🗂️ Anki wasn't open, so I'm opening it " + ("on the desktop..." if on_desktop else "without a screen (nobody is logged in)..."))
    for _ in range(int(wait / 2)):
        sleep(2)
        if anki():
            send("✅ Anki is open.")
            return True
    send("⚠️ Anki didn't start. Open it on the computer, then send /lesson again.")
    return False


def status():
    """One line on Anki and Ollama, for /start."""
    mark = {True: "✅", False: "❌"}
    return f"{mark[anki_up()]} Anki · {mark[ollama_up()]} Ollama"


class Bot:
    """The commands. `run_lesson(argv, chat)` runs one lesson with the chat as its screen."""

    def __init__(self, chat, run_lesson, check=None, state=None):
        self.chat, self.run_lesson, self.thread = chat, run_lesson, None
        self.check = check or (lambda: ready(chat.send))   # Ollama and Anki before a lesson
        self.state = state or status
        self.logs = LOGS
        chat.presses["i:"] = self.ignored
        chat.commands.update({"/start": self.start, "/lesson": self.lesson, "/stop": self.stop, "/help": self.help,
                              "/ignore": self.ignore,
                              "/restart": lambda rest="": self.lesson(f"--restart {rest}"),
                              "/redo": lambda rest="": self.lesson(f"--regenerate {rest}")})

    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, _rest=""):
        self.chat.send("👋 <b>Your HSK 4 lessons</b>\n/lesson starts or continues today's lesson.\n/help shows how to answer.\n"
                       + self.state())

    def help(self, _rest=""):
        self.chat.send_lines(help_lines())

    def lesson(self, rest=""):
        if self.running():
            self.chat.send("A lesson is already running. /stop ends it.")
            return
        try:
            argv = shlex.split(rest)
        except ValueError as e:
            self.chat.send(html.escape(quote=False, s=f"Those flags don't parse: {e}"))
            return
        self.chat.send("⏳ Starting the lesson...")
        self.thread = threading.Thread(target=self._run, args=(argv,), daemon=True)
        self.thread.start()

    def _run(self, argv):
        end = DONE
        try:
            if not self.check():
                return
            self.run_lesson(argv, self.chat)
            if self.chat.slept:
                end = "▶️ Send /lesson to continue from here."
        except SystemExit as e:  # the lesson's own "can't go on" messages, such as Ollama not running
            if e.code not in (None, 0):
                end = f"⚠️ The lesson stopped: {e.code}"
        except Exception as e:  # noqa: BLE001 (tell the chat; the details go to the log)
            traceback.print_exc()
            end = f"⚠️ The lesson stopped with an error: {e!r}. The details are in the bot's log."
        try:
            self.chat.flush()
            self.chat.waiting = False
            self.chat.send(html.escape(end, quote=False))
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    def ignore(self, _rest=""):
        """During a lesson: the current section's time won't count. After one: pick a part of the last lesson."""
        from lesson_flow import IGNORE  # noqa: PLC0415
        if self.running():
            if self.chat.waiting:
                self.chat.close_keyboard()
                self.chat.answers.put(IGNORE)
            else:
                self.chat.send("Send /ignore again at the next question.")
            return
        found = last_run(self.logs)
        if not found:
            self.chat.send("There's no lesson to change yet.")
            return
        day, index, run = found
        timing = run["timing"]
        parts = [(k, e, t) for k, e, t in parts_of() if k in timing.get("seconds", {}) and k not in (timing.get("ignored") or [])]
        if not parts:
            self.chat.send(f"Nothing left to change in the lesson of {day}.")
            return
        keyboard = [[{"text": f"{e} {t} ({timing['seconds'][k] / 60:.0f} min)", "callback_data": f"i:{day}:{index}:{k}"}]
                    for k, e, t in parts]
        self.chat.send(f"🚫 Which part of the lesson of {day} shouldn't count? Its time stays in the log.",
                       {"inline_keyboard": keyboard})

    def ignored(self, data, message):
        """A part picked after /ignore: mark it in that day's log."""
        from lesson_text import write_json  # noqa: PLC0415
        day, index, key = data.split(":")
        path = self.logs / f"{day}.json"
        log = json.loads(path.read_text(encoding="utf-8"))
        timing = log["runs"][int(index)].setdefault("timing", {})
        if key not in timing.setdefault("ignored", []):
            timing["ignored"].append(key)
        write_json(path, log)
        title = dict((k, t) for k, _, t in parts_of()).get(key, key)
        try:
            self.chat.telegram("editMessageReplyMarkup", chat_id=self.chat.owner, message_id=message,
                               reply_markup={"inline_keyboard": [[{"text": f"🚫 {title}", "callback_data": "done"}]]})
        except TelegramError:
            pass
        self.chat.send(html.escape(f"🚫 {title} on {day} won't count. /ignore again for another part.", quote=False))

    def stop(self, _rest=""):
        if not self.running():
            self.chat.send("No lesson is running. /lesson starts one.")
        elif self.chat.waiting:
            self.chat.close_keyboard()
            self.chat.answers.put(":q")
        else:
            self.chat.stopping = True
            self.chat.send("⏹ Stopping at the next question.")


def parts_of():
    """(key, emoji, title) of each part of a lesson, in order."""
    from lesson_flow import PLAN  # noqa: PLC0415
    return [(k, e, t) for k, e, t, _ in PLAN] + [("anki", "🗂️", "Anki review")]


def last_run(logs):
    """(day, run index, run) of the most recent run with timing, or None."""
    for path in sorted(Path(logs).glob("*.json"), reverse=True):
        try:
            runs = json.loads(path.read_text(encoding="utf-8")).get("runs", [])
        except (OSError, ValueError):
            continue
        for index in range(len(runs) - 1, -1, -1):
            if runs[index].get("timing", {}).get("seconds"):
                return path.stem, index, runs[index]
    return None


def lesson_runner(argv, chat):
    import ai_lesson  # noqa: PLC0415 (heavy: only once a lesson starts)
    ai_lesson.main(argv, screen=lambda material, tutor: chat.attach(tutor))


def save_owner(owner, path=CONFIG):
    config = json.loads(Path(path).read_text())
    config["owner"] = owner
    Path(path).write_text(json.dumps(config, indent=2) + "\n")
    Path(path).chmod(0o600)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Daily lessons from Telegram")
    parser.add_argument("--owner", type=int, help="save the chat id that may use the bot, then stop")
    parser.add_argument("--config", type=Path, default=CONFIG)
    args = parser.parse_args(argv)
    config = load_config(args.config)
    if args.owner:
        save_owner(args.owner, args.config)
        print(f"Saved: only chat {args.owner} is answered. Start the bot again to use it.")
        return
    ipv4_only()
    telegram = Telegram(config["token"])
    chat = Chat(telegram, config["owner"])
    Bot(chat, lesson_runner)
    telegram("setMyCommands", commands=[{"command": name, "description": what} for name, what in COMMANDS])
    me = telegram("getMe")
    who = f"chat {config['owner']}" if config["owner"] else "nobody yet: message the bot for your chat id"
    print(f"@{me['username']} is listening (answers {who}). Ctrl-C stops it.", flush=True)
    try:
        chat.poll()
    except KeyboardInterrupt:
        sys.exit("\nStopped.")


if __name__ == "__main__":
    main()
