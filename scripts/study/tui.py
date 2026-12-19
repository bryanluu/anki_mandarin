"""The full-screen study app: one section at a time, with the keys in a bar at the bottom.

The lesson itself knows nothing about this screen. It runs in a second thread and talks through the
same `inp` and `out` it uses in plain mode, plus `plan` and `section`, which say what is coming and
where it is. Everything it prints is also kept as plain text and printed to the normal terminal on
exit (also after a crash), so it ends up in the scrollback for copying.
"""
import base64
import queue
import re
import sys
import threading
import time
from functools import lru_cache

from prompt_toolkit.application import Application, run_in_terminal
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.formatted_text import fragment_list_width
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import BufferControl, FormattedTextControl, HSplit, Layout, UIContent, UIControl, VSplit, Window
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.layout.screen import Char
from prompt_toolkit.output import create_output
from prompt_toolkit.styles import Style
from prompt_toolkit.utils import _CHAR_SIZES_CACHE, get_cwidth

from lesson_flow import PLAN
from prompts import STOP, Prompt

SECTIONS = [("prepare", "⏳", "Preparing")] + [(k, e, t) for k, e, t, _ in PLAN] + [("finish", "🏁", "Results"), ("anki", "🗂️", "Anki review")]
APP_KEYS = [("↑/↓", "scroll"), ("^B/^F", "page up/down"), ("^P/^N", "sections"), ("^Y", "copy"), ("^T", "text view")]
STYLE = Style.from_dict({"tabs": "bg:#303030 #a8a8a8", "tab.now": "bold #ffffff", "tab.view": "bold #ffd75f",
                         "ask": "bold", "busy": "#d7af5f", "mark": "#5fafff bold", "note": "#ffd75f",
                         "bar": "bg:#303030 #a8a8a8", "bar.key": "bold #ffffff", "line": "#585858",
                         "good": "#87d787", "slip": "#ffd75f", "bad": "#ff8787", "title": "bold #87d7ff", "rule": "#5f87af",
                         "quiet": "#a8a8a8"})
# How a line looks, by how it starts (after the indent)
LINE_STYLES = {"✅": "class:good", "🟡": "class:slip", "⚠": "class:slip", "❌": "class:bad", "▶": "class:mark", "💡": "class:quiet",
               "━": "class:rule", "🧐": "class:quiet"}
TITLE = re.compile(r"\S+  \S|\S+ \d+/\d+( |$)")  # "📖  Reading 1/1" or "🌐 2/4 · Translate"


# ------------------------------------------------------------------------ text

EMOJI = re.compile("(.)\ufe0f")
STAND_INS = {}  # "✏️" -> the one character that holds its place while the screen is laid out


def stand_in(match):
    """prompt_toolkit counts ✏️ (✏ plus an invisible "draw as emoji" mark) as one cell, but tmux and
    most terminals draw two, which would shift the rest of the row. So it is laid out as a private
    character that is two cells wide, and drawn as the emoji."""
    emoji = match.group(0)
    if emoji not in STAND_INS:
        char = STAND_INS[emoji] = chr(0xE000 + len(STAND_INS))
        _CHAR_SIZES_CACHE[char] = _CHAR_SIZES_CACHE[emoji] = 2
        Char.display_mappings[char] = emoji
    return STAND_INS[emoji]


def clean(text):
    """Text as the screen lays it out."""
    return EMOJI.sub(stand_in, text).replace("\t", "    ").replace("\r", "")


def original(text):
    """The laid out text with its emoji back, for copying."""
    for emoji, char in STAND_INS.items():
        text = text.replace(char, emoji)
    return text


@lru_cache(maxsize=4096)
def wrap(line, width):
    """The line cut into rows of at most `width` cells. English breaks at spaces, Chinese anywhere, and
    the following rows keep the line's indent."""
    indent = line[:len(line) - len(line.lstrip(" "))]
    if len(indent) > width // 2:
        indent = ""
    rows, row, used, space = [], "", 0, 0  # space: where the row could be cut
    for ch in line:
        size = get_cwidth(ch)
        if used + size > width and row.strip():
            cut = space if ch != " " and ch.isascii() and row[-1:].isascii() and row[:space].strip() else len(row)
            rows.append(row[:cut].rstrip())
            row = indent + row[cut:].lstrip()
            used, space = get_cwidth(row), 0
            if ch == " ":
                continue
        row += ch
        used += size
        if ch == " " or size == 2:
            space = len(row)
    return tuple(rows + [row])


def pack(pairs, width, sep=" · "):
    """(key, meaning) pairs as styled rows that fit `width`, never splitting a pair."""
    rows, row, used = [], [], 0
    for key, meaning in pairs:
        size = get_cwidth(key) + 1 + get_cwidth(meaning)
        if row and used + len(sep) + size > width - 2:
            rows.append(row)
            row, used = [], 0
        if row:
            row.append(("class:bar", sep))
            used += len(sep)
        row += [("class:bar.key", key), ("class:bar", " " + meaning)]
        used += size
    return rows + [row]


class Section:
    def __init__(self, key, emoji, title):
        self.key, self.emoji, self.title = key, clean(emoji), title
        self.lines, self.seconds = [], 0.0
        self.unread = 0     # first line added since the last answer
        self.top = None     # first row on screen once you have scrolled, None: placed automatically

    def rows(self, width):
        """(rows, the row at which the unread lines start)."""
        rows, unread = [], 0
        for n, line in enumerate(list(self.lines)):
            if n == self.unread:
                unread = len(rows)
            rows += [(line, r) for r in wrap(line, width)]
        return rows, unread if self.unread < len(self.lines) else len(rows)

    def first_row(self, width, height):
        """Show the end, unless what is new is taller than the screen: then start where it begins."""
        rows, unread = self.rows(width)
        last = max(0, len(rows) - height)
        return min(last, unread if self.top is None else self.top), last, rows


class Body(UIControl):
    """The viewed section, wrapped and scrolled."""

    def __init__(self, app):
        self.app, self.width, self.height, self.below = app, 80, 20, 0

    def create_content(self, width, height):
        self.width, self.height = width, height = max(1, width), max(1, height or 1)
        first, last, rows = self.app.viewed.first_row(width, height)
        self.below = last - first
        shown = rows[first:first + height]
        return UIContent(get_line=lambda i: [(self.app.line_style(shown[i][0]), shown[i][1])], line_count=len(shown),
                         show_cursor=False)


class Capture:
    """Stands in for stdout while the app runs, so a stray print lands in the section and not on top of it."""
    encoding = "utf-8"

    def __init__(self, out):
        self.out, self.part = out, ""

    def write(self, text):
        *lines, self.part = (self.part + text).split("\n")
        if lines:
            self.out("\n".join(lines))
        return len(text)

    def flush(self):
        pass

    def isatty(self):
        return False


# ------------------------------------------------------------------------- app

class StudyApp:
    def __init__(self, input=None, output=None, clock=time.monotonic):
        self.clock = clock
        self.sections = {k: Section(k, e, t) for k, e, t in SECTIONS}
        self.current = self.viewed = self.sections["prepare"]
        self.plan_minutes, self.session_minutes = {}, None
        self.began = self.entered = clock()
        self.progress = None            # (3, 7) while asking question 3 of 7
        self.prompt = None              # what is being asked, None while the lesson is busy
        self.last_prompt, self.busy_since = None, clock()
        self.answers = queue.Queue()
        self.stopping = False           # Ctrl-C was pressed while busy: stop at the next chance
        self.note = ""                  # a short message in the answer area, gone at the next key
        self.transcript, self.error, self.result = [], None, None
        self.terminal = sys.stdout
        self.body = Body(self)
        self.buffer = Buffer(multiline=False, accept_handler=self._accept)
        self.app = Application(layout=self._layout(), key_bindings=self._keys(), style=STYLE, full_screen=True,
                               mouse_support=False, input=input, output=output or create_output())

    # -- what the lesson calls, from its own thread
    def out(self, text=""):
        self.transcript.append(str(text))
        if getattr(text, "progress", None):
            self.progress = text.progress
        shown = clean(getattr(text, "short", str(text)))
        lines = shown.split("\n")
        if not self.current.lines:
            while len(lines) > 1 and not lines[0]:
                lines.pop(0)
        self.current.lines += lines
        self.app.invalidate()

    def inp(self, prompt=""):
        prompt = prompt if isinstance(prompt, Prompt) else Prompt(prompt, prompt.strip())
        if self.stopping and STOP in prompt.actions:
            self.stopping = False
            answer = ":q"
        else:
            self.prompt = self.last_prompt = prompt
            self.app.invalidate()
            answer = self.answers.get()
        self.transcript.append(prompt + answer)
        self.current.unread = len(self.current.lines)
        if answer.strip():
            if STOP not in prompt.actions:  # a yes/no or a choice: its question is not in the section yet
                self.current.lines += ["", *clean(prompt.short).split("\n")]
            self.current.lines.append("   ▶ " + clean(answer))
        self.current.top = None
        return answer

    def plan(self, minutes, session_minutes):
        self.plan_minutes, self.session_minutes = dict(minutes), session_minutes
        self.began = self.clock()

    def section(self, key):
        """The lesson moves to this section. Coming back to one adds to it."""
        new, now = self.sections[key], self.clock()
        if new is not self.current:
            self.current.seconds += now - self.entered
            self.entered = now
            if self.viewed is self.current:
                self.viewed = new
            self.current, self.progress = new, None
            new.unread, new.top = len(new.lines), None
        self.app.invalidate()

    # -- running
    def run(self, lesson):
        """Run lesson(self) with the screen on. Returns its result, or raises what it raised."""
        stdout, stderr = sys.stdout, sys.stderr
        self.terminal = stdout

        def work():
            try:
                self.result = lesson(self)
                self._ask_to_close()
            except BaseException as e:  # noqa: BLE001 (SystemExit too: raised again in the main thread)
                self.error = e
            self.app.loop.call_soon_threadsafe(self._exit)

        def start():
            self.app.create_background_task(self._tick())
            threading.Thread(target=work, daemon=True).start()
        sys.stdout = sys.stderr = Capture(self.out)
        try:
            self.app.run(pre_run=start)
        finally:
            sys.stdout, sys.stderr = stdout, stderr
            print("\n".join(self.transcript), file=stdout, flush=True)
        if self.error:
            raise self.error
        return self.result

    def _ask_to_close(self):
        self.prompt = self.last_prompt = Prompt("Press Enter to close", "All done. Press Enter to close", [("Enter", "close")])
        self.app.invalidate()
        self.answers.get()

    def _exit(self):
        if self.app.is_running and not self.app.future.done():
            self.app.exit()

    async def _tick(self):
        """Redraw when the clock on screen changes, and only then, so a selection is left alone."""
        import asyncio  # noqa: PLC0415
        shown = None
        while True:
            now = (self._times(), self._busy_text())
            if now != shown:
                shown = now
                self.app.invalidate()
            await asyncio.sleep(0.5)

    # -- answering
    def _accept(self, buffer):
        if self.viewed is not self.current:  # Enter comes back first, so nothing is sent unseen
            self.viewed = self.current
            return True
        if self.prompt is None:
            return True  # busy: keep what was typed
        self._answer(" ".join(buffer.text.split("\n")))
        return False

    def _answer(self, text):
        self.prompt, self.busy_since, self.note = None, self.clock(), ""
        self.answers.put(text)

    def _stop(self):
        """Ctrl-C: the same as :q. Where there is nothing to stop it takes the default answer; while
        busy it stops at the next question, and a second press leaves at once."""
        if self.prompt is not None:
            self.viewed = self.current
            self.buffer.reset()
            self._answer(":q" if STOP in self.prompt.actions else "")
        elif self.stopping:
            self.error = KeyboardInterrupt()
            self._exit()
        else:
            self.stopping = True

    # -- looking around
    def visible_sections(self):
        return [s for s in self.sections.values() if s.lines or s is self.current]

    def look(self, step):
        near = self.visible_sections()
        at = near.index(self.viewed) + step
        if 0 <= at < len(near):
            self.viewed = near[at]
            if self.viewed is not self.current and self.viewed.top is None:
                self.viewed.top = 0

    def scroll(self, rows):
        first, last, _ = self.viewed.first_row(self.body.width, self.body.height)
        self.viewed.top = max(0, min(last, first + rows))

    def section_text(self):
        return original("\n".join(self.viewed.lines)).strip("\n")

    def copy(self):
        """Send the section to the terminal's clipboard (OSC 52). Whether the terminal took it is unknown."""
        data = base64.b64encode(self.section_text().encode()).decode()
        self.app.output.write_raw(f"\x1b]52;c;{data}\x07")
        self.app.output.flush()
        self.note = f"Sent {self.viewed.title} to the clipboard. Nothing to paste? Use ^T instead."

    def text_view(self):
        """The section as plain text on the normal screen, to scroll and select like any other output."""
        def show():
            print(f"\n{self.section_text()}\n\n[Press Enter to go back to the lesson]", file=self.terminal, flush=True)
            try:
                sys.stdin.readline()
            except (EOFError, KeyboardInterrupt, OSError):
                pass
        run_in_terminal(show)

    # -- drawing
    def line_style(self, line):
        start = original(line.lstrip(" "))
        style = LINE_STYLES.get(start[:1])
        return style or ("class:title" if TITLE.match(line) and not start[:1].isalnum() else "")

    def _width(self):
        return self.app.output.get_size().columns

    def _times(self):
        now = self.clock()
        spent = int((self.current.seconds + now - self.entered) / 60)
        planned = self.plan_minutes.get(self.current.key)
        section = f"{spent}/{planned} min" if planned else f"{spent} min"
        total = f"total {int((now - self.began) / 60)}" + (f"/{self.session_minutes}" if self.session_minutes else "")
        return section, total

    def _tabs(self):
        section, total = self._times()
        item = f"{self.progress[0]}/{self.progress[1]}" if self.progress else ""
        right = " · ".join(x for x in (item, section, total) if x) + " "
        left = [("class:tabs", " ")]
        keys = list(self.sections)
        for s in self.sections.values():
            if s is self.current or s is self.viewed:
                left.append(("class:tab.now" if s is self.viewed else "class:tab.view", f"{s.emoji} {s.title}"))
            elif s.lines:
                left.append(("class:tabs", f"{s.emoji}✓"))
            elif keys.index(s.key) > keys.index(self.current.key) and self.plan_minutes.get(s.key, s.key == "finish"):
                left.append(("class:tabs", s.emoji))
            else:
                continue
            left.append(("class:tabs", "  "))
        room = self._width() - fragment_list_width(left)
        if room < get_cwidth(right):  # narrow screen: the section's own time matters most
            right = (f"{item} · {section} " if item else section + " ")
        if room < get_cwidth(right):
            right = ""
        return left + [("class:tabs", " " * (room - get_cwidth(right)) + right)]

    def _busy_text(self):
        if self.prompt is not None:
            return ""
        if self.stopping:
            return "⏳ Stopping after this step. Ctrl-C again leaves right now."
        if self.current.key == "prepare":  # no question yet, only Qwen writing
            return f"⏳ Qwen is writing the lesson... {int(self.clock() - self.busy_since)} s"
        asked = self.last_prompt is not None and ("!", "bad item") in self.last_prompt.actions
        waited = int(self.clock() - self.busy_since)
        return ("⏳ Checking your answer..." if asked else "⏳ Working...") + (f" {waited} s" if waited >= 2 else "")

    def _ask_rows(self):
        width, prompt = self._width() - 1, self.prompt
        if self.note:
            text, style = self.note, "class:note"
        elif self.viewed is not self.current:
            text, style = f"Looking back at {self.viewed.title}. Esc returns to {self.current.title}.", "class:note"
        elif prompt is None:
            text, style = self._busy_text(), "class:busy"
        else:
            text, style = prompt.short, "class:ask"
        if not self.note and self.body.below:
            text += "  ▼ more below"
        rows = [r for line in clean(text).split("\n") for r in wrap(line, width)]
        return [(style, r) for r in rows]

    def _bar_rows(self):
        back = self.viewed is not self.current
        actions = [("Esc", "back to the lesson")] if back else list(self.prompt.actions) if self.prompt is not None else [("^C", "stop")]
        return pack(actions, self._width()) + pack(APP_KEYS, self._width())

    def _layout(self):
        def rows(get):
            def text():
                out = []
                for n, row in enumerate(get()):
                    out += [("", "\n")] * bool(n) + ([row] if isinstance(row, tuple) else [("class:bar", " "), *row])
                return out
            return dict(content=FormattedTextControl(text), height=lambda: Dimension.exact(max(1, len(get()))))
        entry = Window(BufferControl(self.buffer), wrap_lines=True, height=Dimension(min=1, max=4), dont_extend_height=True)
        return Layout(HSplit([
            Window(FormattedTextControl(self._tabs), height=1, style="class:tabs"),
            Window(self.body),
            Window(height=1, char="─", style="class:line"),
            Window(**rows(self._ask_rows)),
            VSplit([Window(FormattedTextControl([("class:mark", "▶ ")]), width=2, dont_extend_width=True), entry]),
            Window(**rows(self._bar_rows), style="class:bar"),
        ]), focused_element=entry)

    def _keys(self):
        kb = KeyBindings()

        def bind(*names, **how):
            def wrapper(fn):
                def run(event):
                    self.note = ""
                    fn()
                for name in names:
                    kb.add(name, **how)(run)
            return wrapper
        bind("c-c", "<sigint>")(self._stop)
        bind("pageup", "c-b")(lambda: self.scroll(-max(1, self.body.height - 2)))
        bind("pagedown", "c-f")(lambda: self.scroll(max(1, self.body.height - 2)))
        bind("up")(lambda: self.scroll(-1))
        bind("down")(lambda: self.scroll(1))
        bind("c-p")(lambda: self.look(-1))
        bind("c-n")(lambda: self.look(1))
        bind("c-y")(self.copy)
        bind("c-t")(self.text_view)

        @bind("escape", eager=True)  # at once, instead of waiting for an Alt combination
        def back():
            self.viewed, self.current.top = self.current, None
        return kb
