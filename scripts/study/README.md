# 🎓 Study Tools

*   [`ai_lesson.py`](#-daily-hsk-4-lesson): a guided daily HSK 4 lesson, written by a local Qwen model, that ends by adding the new cards to Anki.
*   [`cli_writing_practice.py`](#%EF%B8%8F-writing-practice): a terminal writing quiz for `written` cards.

## 📖 Daily HSK 4 Lesson

```bash
python scripts/study/ai_lesson.py
```

It needs **Anki Desktop with AnkiConnect**, and **[Ollama](https://ollama.com)** on `localhost:11434` with the model `qwen4`. See the [main README](../../README.md#️-prerequisites) for the Python packages.

The app opens full screen. Qwen writes the lesson in the background while you study, so the first sections are ready first.

![Reading: a dialogue with a comprehension question](../../docs/images/lesson-reading.png)

![Practice: Qwen accepts a different but correct translation](../../docs/images/lesson-practice.png)

### What's in a lesson

| Section | What happens |
|---|---|
| 🎓 Intro | Today's texts, new words and time plan |
| 🔥 Warm-up | Up to 6 items you missed in earlier lessons, if any are due |
| 📖 Reading | A dialogue for each text, with comprehension questions |
| 🆕 New words | The cards that will be added to Anki |
| 📐 Grammar | The textbook's grammar points, explained in English by Qwen, with the pattern picked out in the examples |
| ✏️ Practice | Retell cloze, fill in the blank, rearrange, translate, correct the sentence |
| 🏁 Finish | Your score, adding the cards, the deck's daily limits, AnkiWeb sync |
| 🗂️ Anki | Review for the time left of the 55 minutes (10 to 40) |

### Answering questions

| Type | To |
|---|---|
| `Enter` | skip the question |
| `?` | show or hide the pinyin of the blanks |
| `?word` or `?sentence` | look it up, then return to the question (at multiple-choice questions and "Press Enter" pauses, such as in New words and Grammar, the word alone is enough) |
| `ok` | say that a sentence to correct is already correct |
| `!` | flag a bad item, which isn't counted |
| `??question` | ask the tutor (also in plain mode) |
| `:help` | show the help page (also in plain mode) |
| `:q`, `Ctrl-C` or `Esc` twice | stop the lesson |

*   **Word bag (🎒):** blanks and translations show the answers mixed with other words from the same text.
*   **Grading:** exact matches count at once. Otherwise Qwen judges the answer as correct, acceptable or wrong.
*   **Look-ups:** a word already in the deck is made due today. At the end you choose which unknown words get a card.
*   **Grey words** are names of people and places, not study material.
*   **Tutor (🦉):** ask Qwen anything about the lesson, in English or Chinese. It knows today's texts, words and grammar and what is on your screen, and answers in English with examples. It will give answers when you ask, so use it as you see fit. The questions and answers are saved in the study log.

### Keys

| Key | Action |
|---|---|
| `↑` / `↓` | scroll |
| `Ctrl-B` / `Ctrl-F` (or `PgUp` / `PgDn`) | page up / down |
| `Ctrl-P` / `Ctrl-N` | look at other sections |
| `Esc` | back to the current section (in the lesson itself, press it twice within 3 seconds to stop) |
| `Tab` | see what Qwen is writing |
| `Ctrl-Y` | copy |
| `Ctrl-T` | open or close the tutor |
| `Ctrl-R` | plain text view, for selecting text |
| `Ctrl-G` | help: every key and how to answer (also `:help`, or the ❔ tab) |

**Mouse:** click a section tab to look at it, or a key in the bottom bar to use it. The wheel scrolls. Drag over text to select it; letting go copies it to your clipboard. In tmux this needs `set -g mouse on`.

The whole lesson is also printed to the terminal when you leave.

### Stopping and continuing

*   **Same day:** the next run continues where you stopped.
*   **New day:** the app asks whether to continue the unfinished lesson or redo it with new material.
*   **Finished:** a lesson is done once its cards are confirmed in Anki. The next run starts the next texts.

Missed and skipped items come back in the warm-up the next day. A correct answer brings the item back 3 days later, and a second one retires it.

**Breaks.** The log keeps each section's real time, and marks breaks in it (`away_seconds`). The Anki block, the deck's limits and a later run the same day leave breaks out. The sleep timer: after 8 minutes with no key, click or message, a notice; after 10, the lesson stops and saves your place, and that wait is a break. The Anki review and yes/no questions are not timed. In plain mode, a question that takes over 10 minutes counts as a break.

**Not counting a part.** If a part wasn't a fair measure (you were interrupted, or fell asleep in the Anki review), type `:ignore` at any question to leave the current part's time out (`/ignore` in Telegram, which also works after the lesson). Before the Anki review, **☕ pause first** (`p`) stops the clock until you start the review. At the end of the Anki review, **⏸️ finished after a break** (`b`) does the same for the review. Afterwards, `:ignore` at the app's last screen, `ai_lesson.py --ignore` or `/ignore` in Telegram lists the last lesson's parts to pick from. The time stays in the log, under `ignored`; the time table shows it as not counted.

### From your phone (Telegram)

The lesson also runs as a Telegram chat with your own bot (`@anki_mandarin_bot`). Each question is a message, with its keys as buttons. Lookups, `??question` and `:help` work as in the app.

| Command | What it does |
|---|---|
| `/lesson` | start or continue today's lesson (flags after it go to `ai_lesson.py`) |
| `/stop` | stop the lesson, like `:q` |
| `/ignore [DATE]` | during a lesson: don't count this part's time; after one: pick a part of the last lesson, or of that date's |
| `/restart` | begin the lesson again, same material |
| `/redo` | begin it again, everything written anew |
| `/help` | how to answer, and the commands |

The bot runs on this computer, next to Anki and Ollama, so the computer must be on. Before each lesson it checks both. If Anki is closed, the bot opens it: on the desktop when someone is logged in, otherwise with no screen (after a reboot, for example). A headless Anki can't be seen; to use Anki on the desktop again, close it with `flatpak kill net.ankiweb.Anki` and open it as usual. `/start` shows whether Anki and Ollama are up. The bot answers only its owner's chat. The token and the owner's chat id are in `~/.config/anki_mandarin/telegram.json`, which is never committed.

**Setting it up (once):**

1. In Telegram, message @BotFather, send `/newbot`, and keep the token it gives you.
2. Save the token (paste it when the command waits; it is not shown):
   ```bash
   mkdir -p ~/.config/anki_mandarin && read -rs T && printf '{"token": "%s"}\n' "$T" > ~/.config/anki_mandarin/telegram.json && chmod 600 ~/.config/anki_mandarin/telegram.json
   ```
3. Run `python scripts/study/telegram_bot.py` and send the bot a message. It replies with your chat id and the command that saves it (`--owner ID`). Stop the bot (Ctrl-C) and run that command.
4. Install it as a service, so it starts with the computer and restarts by itself:
   ```bash
   make services
   ```

Its output: `journalctl --user -u anki-mandarin-bot -f`. After changing the code, restart it: `systemctl --user restart anki-mandarin-bot`. It runs the code of the branch that is checked out.

### From a browser

The lesson also runs as a web page: buttons for the keys, a tutor panel, the lesson's history (with "Don't count") and settings. It's reachable from your own devices only, over Tailscale, at https://main-framework.shire-tegu.ts.net:10000. Like the bot, it checks Anki and Ollama before each lesson and opens Anki if needed. One lesson runs at a time, in whichever of the terminal, Telegram and the browser started it; the others say where it is. A page that loses its connection reconnects and catches up, so you can also switch from the iPad to the iPhone mid-lesson.

**On the Home Screen:** open the address on the iPhone or iPad, then Share → Add to Home Screen (in Firefox: ☰ → Share). Added from Safari, it opens full screen like an app, as "AM Trainer" (short for Anki Mandarin) with the 汉 icon. Tailscale must be connected.

**A demo** with a recorded lesson, for anyone, is at https://bryanluu.github.io/anki_mandarin/. Answers there are checked against the expected text only, with no LLM.

**Setting it up (once):**

1. Build the page and install the server as a service (`make web` again after the page changes):
   ```bash
   make install
   ```
2. Put it on the tailnet (HTTPS, port 10000; not Funnel, so not on the internet):
   ```bash
   make tailnet
   ```

The server only answers requests that come through `tailscale serve`, which says who is asking. To allow only your own login, save it in `~/.config/anki_mandarin/web.json` as `{"allowed": ["you@github"]}`. Its output: `journalctl --user -u anki-mandarin-web -f`; after changing the Python code: `systemctl --user restart anki-mandarin-web`. For working on the page itself, see [web/README.md](../../web/README.md).

### Options

| Flag | Effect |
|---|---|
| `--plan-only` | show today's plan (no Ollama needed) |
| `--dry-run` | print the whole lesson with answers, without running it |
| `--plain` | line by line instead of full screen |
| `--section 4A-L03-T2` | start from this text, also to repeat one |
| `--restart` | begin an unfinished lesson again, with the same material |
| `--regenerate` | have the material written again |
| `--session-minutes 55` | length of the whole session |
| `--anki-minutes 20` | fixed Anki time |
| `--min-new` / `--max-new` | how many new words a day |
| `--no-warmup`, `--no-dialogue`, `--skip-exercises` | leave parts out |
| `--no-limits`, `--no-sync` | leave the deck limits alone, don't sync |
| `--limits-only` | only set the deck's daily limits, then sync |
| `--ignore [DATE] [PART]` | leave a part of a lesson out of the timing, e.g. `--ignore 2026-12-20 anki`; without DATE the most recent lesson, without PART it asks which |

`--help` lists them all.

### Files

| Path | Contents |
|---|---|
| `data/reference/lesson_sources.json` | the textbooks to use, in order |
| `data/lessons/DATE.json` | the written material, reused by later runs |
| `data/study_logs/DATE.json` | answers, look-ups and timing |
| `data/progress.json` | finished texts |
| `data/names.json` | names that Qwen used |

Only `data/reference/` is in Git. To add a textbook, put its lesson file there and add a line to `lesson_sources.json`.

### Code

| File | Role |
|---|---|
| `ai_lesson.py` | entry point, day planning, card generation |
| `lesson_flow.py` | runs the sections and keeps the time |
| `tui.py`, `prompts.py` | the full-screen app and its key bar |
| `tutor.py` | the tutor |
| `help.py` | the help page |
| `generation.py` | writes the lesson in the background |
| `lesson_text.py`, `exercises.py` | readings, questions and grading |
| `warmup.py`, `resume.py` | missed items and unfinished lessons, both read from the study logs |
| `lookup.py`, `names.py` | word look-ups and grey names |
| `anki_inject.py` | adds and checks cards, daily limits, sync |
| `telegram_chat.py`, `telegram_bot.py` | the lesson as a Telegram chat, and the bot |
| `web_screen.py`, `web_server.py` | the lesson as events for a web page, and its server |
| `web_demo.py` | a lesson offline (no Ollama or Anki, nothing saved), for the page and its demo |
| `lesson_guard.py` | one lesson at a time, across the terminal, Telegram and the browser |
| `check_judge.py` | tries Qwen's grading on fixed answers (needs Ollama) |

The web page is in [`web/`](../../web/README.md) (React and TypeScript, with its own tests). The Python tests need neither Anki nor Ollama:

```bash
for t in tests/test_*.py; do python "$t" || echo "FAILED: $t"; done
```

## ✍️ Writing Practice

A quiz for `written` cards. It can use Qwen to write sentences; `--no-llm` turns that off.

```bash
python scripts/study/cli_writing_practice.py --rated 14 --count 5 --level 4
python scripts/study/cli_writing_practice.py --rated 14 --count 5 --level 4 --no-llm
```
