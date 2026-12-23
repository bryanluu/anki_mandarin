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
import shlex
import sys
import threading
import traceback
from pathlib import Path

from telegram_chat import COMMANDS, CONFIG, Chat, Telegram, help_lines, ipv4_only, load_config

DONE = "🏁 That's the lesson. /lesson starts the next one."


class Bot:
    """The commands. `run_lesson(argv, chat)` runs one lesson with the chat as its screen."""

    def __init__(self, chat, run_lesson):
        self.chat, self.run_lesson, self.thread = chat, run_lesson, None
        chat.commands.update({"/start": self.start, "/lesson": self.lesson, "/stop": self.stop, "/help": self.help,
                              "/restart": lambda rest="": self.lesson(f"--restart {rest}"),
                              "/redo": lambda rest="": self.lesson(f"--regenerate {rest}")})

    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, _rest=""):
        self.chat.send("👋 <b>Your HSK 4 lessons</b>\n/lesson starts or continues today's lesson.\n/help shows how to answer.")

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
            self.run_lesson(argv, self.chat)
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

    def stop(self, _rest=""):
        if not self.running():
            self.chat.send("No lesson is running. /lesson starts one.")
        elif self.chat.waiting:
            self.chat.close_keyboard()
            self.chat.answers.put(":q")
        else:
            self.chat.stopping = True
            self.chat.send("⏹ Stopping at the next question.")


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
