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
from itertools import groupby

from prompt_toolkit.application import Application, run_in_terminal
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.formatted_text import fragment_list_width
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import BufferControl, FormattedTextControl, HSplit, Layout, UIContent, UIControl, VSplit, Window
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.layout.screen import Char
from prompt_toolkit.mouse_events import MouseButton, MouseEventType
from prompt_toolkit.output import create_output
from prompt_toolkit.styles import Style
from prompt_toolkit.utils import _CHAR_SIZES_CACHE, get_cwidth

import names
from lesson_flow import PLAN
from prompts import ASLEEP, GONE, STOP, YES_NO, Prompt
from exercises import NO_CHANGE, squash
from tutor import question, still_open
import help as help_page

SECTIONS = [(k, e, t) for k, e, t, _ in PLAN] + [("finish", "🏁", "Results"), ("anki", "🗂️", "Anki review")]
APP_KEYS = [("↑/↓", "scroll"), ("^B/^F", "page up/down"), ("^P/^N", "sections"), ("^Y", "copy"), ("^R", "text view")]
TUTOR_KEY = ("^T", "tutor")
HELP_KEY = ("^G", "help")
STOP_KEYS = "Esc Esc, ^C or :q"
ESC_SECONDS = 3
MATERIAL_KEY = ("Tab", "what Qwen is writing")
# Each section's colour, for its tab and its title
COLOURS = {"material": "#585858", "intro": "#005f87", "warmup": "#af5f00", "reading": "#005faf", "words": "#00875f",
           "grammar": "#5f5faf", "practice": "#875faf", "tutor": "#875f00", "help": "#005f5f", "finish": "#5f8700", "anki": "#5f5f87"}
STYLE = Style.from_dict({
    "tabs": "bg:#303030 #a8a8a8", "tab.done": "#87d787", "tab.item": "bold #ffffff", "tab.late": "bold #ffaf5f",
    "ask": "bold #87d7ff", "busy": "#d7af5f", "note": "#ffd75f", "line": "#585858",
    "bar": "bg:#303030 #a8a8a8", "bar.key": "bg:#4e4e4e bold #ffffff", "bar.stop": "bg:#870000 bold #ffffff",
    "good": "#87d787", "slip": "#ffd75f", "bad": "bold #ff8787", "quiet": "#a8a8a8", "title": "bold #87d7ff",
    "count": "bold #ffd75f", "mark": "bg:#1c3a5f bold #afd7ff",
    "mark.good": "bg:#1f4a2a bold #afffaf", "mark.slip": "bg:#4a4214 bold #ffffaf", "mark.bad": "bg:#5f1f1f bold #ffd7d7", "blank": "bg:#ffd75f bold #000000", "pinyin": "#ffafd7",
    "key": "bold #ffd75f", "selected": "reverse", "tutor": "#e4e4e4", "name": "#808080", "word": "bold #ffffff", "right": "bold #87d787",
    "plain": "#e4e4e4", "pattern": "bold #87d7ff underline", "who0": "bold #5fd7d7", "who1": "bold #ffaf87", "who2": "bold #afafff", "who3": "bold #afd75f",
    **{f"section.{key}": f"bg:{colour} bold #ffffff" for key, colour in COLOURS.items()}})
# How a line looks, by how it starts (after the indent)
LINE_STYLES = {"✅": "class:good", "🟡": "class:slip", "⚠": "class:slip", "❌": "class:bad", "▶": "class:mark", "⏳": "class:busy", "·": "class:quiet", "█": "class:good", "░": "class:good", "💡": "class:quiet", "🎒": "class:quiet",
               "🧐": "class:quiet", "💬": "class:plain", "🧩": "class:plain", "🔀": "class:slip", "🦉": "class:tutor", "❓": "class:ask"}
VERDICTS = {"✅": "class:mark.good", "🟡": "class:mark.slip", "❌": "class:mark.bad"}  # how your answer was judged
BAND = re.compile(r"\S  \S")          # a section title: "📖  Reading 1/1"
COUNT = re.compile(r"(?<=^. )\d+/\d+")  # a question title: "🌐 2/4 · Translate"
BLANK = re.compile(r"_{4}")
TONES = "āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ"
PINYIN = re.compile(rf"[A-Za-zü{TONES}]*[{TONES}][A-Za-zü'{TONES}]*")
READING = re.compile(rf"[\u4e00-\u9fff]   ([A-Za-zü' {TONES}]+)$")  # after a word: also syllables without a tone
ENGLISH = re.compile(r"\([^()]*[A-Za-z]{2}[^()]*\)")
SPEAKER = re.compile(r"^   ([^\s：]{1,6}：)")
CHOICE = re.compile(r"^ +([A-D]|\d)\. ")
WORD = re.compile(r"^   ([\u4e00-\u9fff]+)  ")
SOLUTION = re.compile(r"^   .*?(?:Answer|Reference|More natural): (.+)")
CHINESE = re.compile(r"[\u4e00-\u9fff]+")
SPEAKERS = {}  # name -> its colour number, in the order they first speak
SPOKEN = {}    # name -> the pattern that finds it elsewhere, as in a question about the reading


def spoken(name):
    """Where a speaker's name is meant in other lines. A Latin letter (A, B) only right next to Chinese,
    as in "B为什么…", so the A of "A. 选项" or of an English sentence stays as it is."""
    if name not in SPOKEN:
        cjk = "\u3400-\u9fff"
        word = re.escape(name)
        SPOKEN[name] = re.compile(word if re.search(f"[{cjk}]", name) else
                                  rf"(?<![A-Za-z])(?:(?<=[{cjk}]){word}(?![A-Za-z])|{word}(?=[{cjk}]))")
    return SPOKEN[name]

# ------------------------------------------------------------------------ text

EMOJI = re.compile("(.)\ufe0f")
STAND_INS = {}  # "✏️" -> the one character that holds its place while the screen is laid out


def stand_in(match):
    """prompt_toolkit counts ✏️ (✏ plus an invisible "draw as emoji" mark) as one cell, but tmux and
    most terminals draw two, which would shift the rest of the row. So it is laid out as a private
    character that is two cells wide, and drawn as the emoji.
    Both cells are blanked first: tmux draws ✏ in one cell and then widens it, and if an old emoji began
    in the second cell, what is left of it makes the next write erase the new one."""
    emoji = match.group(0)
    if emoji not in STAND_INS:
        char = STAND_INS[emoji] = chr(0xE000 + len(STAND_INS))
        drawn = Char.display_mappings[char] = "  \b\b" + emoji
        _CHAR_SIZES_CACHE[char] = _CHAR_SIZES_CACHE[drawn] = 2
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
def cuts(line, width):
    """Where to cut the line into rows of at most `width` cells: (indent to add, start, end) per row.
    English breaks at spaces, Chinese anywhere, and the following rows keep the line's indent."""
    indent = line[:len(line) - len(line.lstrip(" "))]
    if len(indent) > width // 2:
        indent = ""
    rows, pad, start, used, space = [], "", 0, 0, 0  # space: where the row could be cut
    for i, ch in enumerate(line):
        size = get_cwidth(ch)
        if used + size > width and line[start:i].strip():
            in_word = ch != " " and ch.isascii() and line[i - 1].isascii()
            cut = space if in_word and line[start:space].strip() else i
            rows.append((pad, start, start + len(line[start:cut].rstrip())))
            pad, start = indent, cut + (len(line[cut:i]) - len(line[cut:i].lstrip()))
            if ch == " ":
                start = i + 1
            used, space = len(pad) + get_cwidth(line[start:i]), start
            if ch == " ":
                continue
        used += size
        if ch == " " or size == 2:
            space = i + 1
    return tuple(rows + [(pad, start, len(line))])


def wrap(line, width):
    """The line's rows as text."""
    return tuple(pad + line[start:end] for pad, start, end in cuts(line, width))


def know_speakers(speakers):
    """Give a text's speakers their colours before any of its lines is drawn, so a name in the scene above the
    dialogue (在餐厅里，安妮…) already has the colour it gets when they speak."""
    new = [f"{s}：" for s in speakers if f"{s}：" not in SPEAKERS]
    for who in new:
        SPEAKERS.setdefault(who, len(SPEAKERS))
    if new:
        _paint.cache_clear()   # lines drawn before now kept the old colours


def paint(line):
    """One style per character: the line's own colour, with the parts that matter picked out."""
    return _paint(line, names.pattern())  # the pattern changes when you look up a new name


def paint_in(line, key, app):
    """paint, with the grammar pattern picked out in the Grammar section."""
    return _paint(line, names.pattern(), app.emphasis if key == "grammar" else None)


@lru_cache(maxsize=4096)
def _paint(line, name_pattern, emphasis=None):
    start = original(line.lstrip(" "))[:1]
    emoji = line[:1] and get_cwidth(line[0]) == 2 and not CHINESE.match(line) and not line[0].isalnum()
    base = LINE_STYLES.get(start) or ("class:title" if emoji and start not in "，。！？：；（）" else "")
    styles = [base] * len(line)

    def mark(pattern, style, group=0):
        for m in pattern.finditer(line):
            styles[m.start(group):m.end(group)] = [style] * (m.end(group) - m.start(group))
    if base == "class:mark":  # your own answer stays as it is
        indent = len(line) - len(line.lstrip(" "))
        return [""] * indent + styles[indent:]
    if base in ("class:quiet", "class:slip"):
        mark(CHINESE, "class:word")
    mark(WORD, "class:word", 1)
    mark(ENGLISH, "class:quiet")
    mark(PINYIN, "class:pinyin")
    mark(READING, "class:pinyin", 1)
    mark(COUNT, "class:count")
    mark(CHOICE, "class:key", 1)
    mark(SOLUTION, "class:right", 1)
    mark(name_pattern, "class:name")
    speaker = SPEAKER.match(line)
    if speaker:
        mark(SPEAKER, f"class:who{SPEAKERS.setdefault(speaker.group(1), len(SPEAKERS)) % 4}", 1)
    for who, number in SPEAKERS.items():   # the same name in a question keeps its colour
        if who != (speaker and speaker.group(1)):
            mark(spoken(who.removesuffix("：")), f"class:who{number % 4}")
    if emphasis:
        mark(emphasis, "class:pattern")
    mark(BLANK, "class:blank")
    return styles


def join(chars, styles):
    """Characters and their styles as (style, text) pieces."""
    pieces = []
    for style, group in groupby(zip(styles, chars), key=lambda pair: pair[0]):
        pieces.append((style, "".join(ch for _, ch in group)))
    return pieces


def pack(pairs, width, sep=" · ", click=None):
    """(key, meaning) pairs as styled rows that fit `width`, never splitting a pair. With `click`,
    click(key) gives what a click on that key does (or None); "^P/^N" is two keys."""
    rows, row, used = [], [], 0
    for key, meaning in pairs:
        size = get_cwidth(key) + 1 + get_cwidth(meaning)
        if row and used + len(sep) + size > width - 2:
            rows.append(row)
            row, used = [], 0
        if row:
            row.append(("class:bar", sep))
            used += len(sep)
        style = "class:bar.stop" if meaning == "stop" else "class:bar.key"
        parts = key.split("/") if click and "/" in key and all(click(k) for k in key.split("/")) else [key]
        for n, part in enumerate(parts):
            row += [(style, "/")] * bool(n) + [clicked(style, part, click and click(part))]
        row.append(("class:bar", " " + meaning))
        used += size
    return rows + [row]


def clicked(style, text, action):
    """A piece of text that does `action` when clicked (on release), or plain text without one."""
    if not action:
        return (style, text)

    def handler(event):
        if event.event_type != MouseEventType.MOUSE_UP:
            return NotImplemented
        action()
    return (style, text, handler)


class Answer(str):
    """A line with your answer. `style` is set once it has been judged: green, yellow or red."""
    style = None


class Section:
    def __init__(self, key, emoji, title):
        self.key, self.emoji, self.title = key, clean(emoji), title
        self.lines, self.seconds = [], 0.0
        self.unread = 0     # first line added since the last answer
        self.top = None     # first row on screen once you have scrolled, None: placed automatically
        self.judging = None  # your last answer, until its verdict comes

    def content(self):
        return list(self.lines)

    def rows(self, width):
        """(rows, the row at which the unread lines start)."""
        rows, unread = [], 0
        content = self.content()
        for n, line in enumerate(content):
            if n == self.unread:
                unread = len(rows)
            rows += [(line, *cut) for cut in cuts(line, width)]
        return rows, unread if self.unread < len(content) else len(rows)

    def first_row(self, width, height):
        """Show the end, unless what is new is taller than the screen: then start where it begins."""
        rows, unread = self.rows(width)
        last = max(0, len(rows) - height)
        return min(last, unread if self.top is None else self.top), last, rows


class MaterialView(Section):
    """What Qwen is writing in the background. Tab opens it."""

    def __init__(self, material):
        super().__init__("material", "📦", "Lesson material")
        self.material = material

    def content(self):
        ready = "all written" if not self.material.busy() else "being written"
        return [clean(x) for x in (f"{self.emoji}  {self.title}   {ready}", "", *self.material.describe())]


class TutorView(Section):
    """Questions to the tutor and its answers. ^T opens it."""

    def __init__(self):
        super().__init__("tutor", "🦉", "Tutor")
        self.lines = ["🦉  Tutor", "", "   Ask anything about today's lesson, in English or Chinese, and press Enter.",
                      "   ??question asks from any question in the lesson. Esc goes back."]
        self.thinking = False


class HelpView(Section):
    """Every key and how to answer. ^G, the ❔ tab or :help opens it."""

    def __init__(self, keys):
        super().__init__("help", "❔", "Help")
        self.lines = [clean(line) for line in help_page.lines(keys, {k: (e, t) for k, e, t in SECTIONS})]


class Body(UIControl):
    """The viewed section, wrapped and scrolled."""

    def __init__(self, app):
        self.app, self.width, self.height, self.below = app, 80, 20, 0
        self.first, self.shown = 0, []   # the rows on screen, for the mouse

    def create_content(self, width, height):
        self.width, self.height = width, height = max(1, width), max(1, height or 1)
        first, last, rows = self.app.on_screen().first_row(width, height)
        self.below = last - first
        shown = rows[first:first + height]
        self.first, self.shown = first, shown
        return UIContent(get_line=lambda i: self.draw(*shown[i], row=first + i), line_count=len(shown), show_cursor=False)

    def mouse_handler(self, event):
        """The wheel scrolls; dragging selects, and letting go copies the selection."""
        kind, app = event.event_type, self.app
        app.stir()
        if kind in (MouseEventType.SCROLL_UP, MouseEventType.SCROLL_DOWN):
            app.scroll(-3 if kind == MouseEventType.SCROLL_UP else 3)
            return None
        if event.button != MouseButton.LEFT and kind != MouseEventType.MOUSE_UP:
            return NotImplemented
        spot = self.spot(event.position.y, event.position.x)
        if kind == MouseEventType.MOUSE_DOWN:
            app.selection = Selection(app.on_screen(), spot)
        elif app.selection and kind == MouseEventType.MOUSE_MOVE:
            app.selection.end = spot
        elif app.selection and kind == MouseEventType.MOUSE_UP:
            app.selection.end = spot
            app.copy_selection()
        return None

    def spot(self, y, x):
        """(row, character) at row y, character x of what is drawn there. prompt_toolkit has already
        turned the screen column into a character position, so a Chinese character counts once."""
        y = max(0, min(y, len(self.shown) - 1))
        if not self.shown:
            return (0, 0)
        line, pad, start, end = self.shown[y]
        return (self.first + y, max(start, min(end, start + x - len(pad))))

    def draw(self, line, pad, start, end, row=None):
        if BAND.match(line):  # a section title, as a band across the screen
            text = pad + line[start:end]
            return [(f"class:section.{self.app.on_screen().key}", text + " " * (self.width - get_cwidth(text)))]
        styles = paint_in(line, self.app.on_screen().key, self.app)[start:end]
        if getattr(line, "style", None):  # your answer, coloured by how it was judged
            styles = [line.style if s == "class:mark" else s for s in styles]
        picked = self.app.selection.columns(row, start, end, self.app.on_screen()) if self.app.selection and row is not None else None
        if picked:
            styles = [s + " class:selected" if picked[0] <= start + n < picked[1] else s for n, s in enumerate(styles)]
        return [("", pad), *join(line[start:end], styles)]


class Selection:
    """Text picked out with the mouse in one section: from `start` to `end`, each (row, character)."""

    def __init__(self, section, spot):
        self.section, self.start = section, spot
        self.end = spot

    def span(self):
        return min(self.start, self.end), max(self.start, self.end)

    def columns(self, row, start, end, section):
        """The characters [from, to) of this row that are selected, or None."""
        (r0, c0), (r1, c1) = self.span()
        if section is not self.section or not r0 <= row <= r1 or (r0, c0) == (r1, c1):
            return None
        return (c0 if row == r0 else start, c1 if row == r1 else end)

    def text(self, rows):
        """The selected text: wrapped rows of one line are joined, lines keep their breaks."""
        (r0, c0), (r1, c1) = self.span()
        out, last = [], None
        for n in range(r0, min(r1, len(rows) - 1) + 1):
            line, _, start, end = rows[n]
            piece = line[c0 if n == r0 else start:c1 if n == r1 else end]
            if last is not None and not (line is last[0] and start == last[1]):
                out.append("\n")
            out.append(piece)
            last = (line, end)
        return original("".join(out))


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
    def __init__(self, input=None, output=None, clock=time.monotonic, material=None, tutor=None):
        self.clock = clock
        self.exercise_open = False   # a question waits for its answer: the tutor gives hints
        self.sections = {k: Section(k, e, t) for k, e, t in SECTIONS}
        self.current = self.viewed = self.sections["intro"]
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
        self.material = material        # a Generation, or None when everything was given
        self.material_view = MaterialView(material) if material else None
        self.emphasis = None  # the grammar pattern's Chinese, picked out in the Grammar section
        self.selection = None  # text picked out with the mouse
        self.esc_pressed = float("-inf")  # when Esc was last pressed in the lesson: twice stops it
        self.tutor = tutor     # a Tutor, or None
        self.tutor_view = TutorView() if tutor else None
        keys = [("Esc", "back to the lesson; in the lesson itself, twice stops it"), ("^C", "stop the lesson (like :q)"),
                *APP_KEYS, *([MATERIAL_KEY] if material else []), *([TUTOR_KEY] if tutor else []), HELP_KEY]
        self.help_view = HelpView(keys)
        self.waiting, self.wait_began = None, 0.0  # the Job this section waits for
        self.body = Body(self)
        self.buffer = Buffer(multiline=False, accept_handler=self._accept)
        self.active_at = time.time()    # the last key, click or scroll: the lesson's sleep timer watches it
        self.on_ignore = None           # set by ai_lesson: :ignore at the last screen
        self.buffer.on_text_changed += lambda _: self.stir()
        self.app = Application(layout=self._layout(), key_bindings=self._keys(), style=STYLE, full_screen=True,
                               mouse_support=True, input=input, output=output or create_output())
        if material:
            material.on_change = self.app.invalidate

    # -- what the lesson calls, from its own thread
    def out(self, text=""):
        self.transcript.append(str(text))
        self.exercise_open = still_open(text, self.exercise_open)
        if getattr(text, "progress", None):
            self.progress = text.progress
        shown = clean(getattr(text, "short", str(text)))
        lines = shown.split("\n")
        if not self.current.lines:
            while len(lines) > 1 and not lines[0]:
                lines.pop(0)
        answer = self.current.judging
        verdict = next((VERDICTS.get(line.strip()[:1]) for line in lines if line.strip()), None)
        if answer is not None and verdict:
            answer.style, self.current.judging = verdict, None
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
        if answer in (ASLEEP, GONE):  # the sleep timer stopped the lesson: nothing was typed
            self.note = ""
            return answer
        self.transcript.append(prompt + answer)
        self.current.unread = len(self.current.lines)
        self.current.judging = None  # a verdict only belongs to the answer just given
        if answer.strip():
            if STOP not in prompt.actions:  # a yes/no or a choice: its question is not in the section yet
                self.current.lines += ["", *clean(prompt.short).split("\n")]
            self.current.judging = Answer("   ▶ " + clean(answer))
            self.current.lines.append(self.current.judging)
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

    def stir(self, noticed=False):
        """You are there: the sleep timer starts again, and its notice makes way for a welcome back."""
        self.active_at = time.time()
        if noticed or self.note.startswith("⏰"):
            from lesson_flow import welcome_back  # noqa: PLC0415
            self.note = welcome_back()

    def notice(self, text):
        """The sleep timer's warning, in the note line; any key keeps going."""
        self.note = f"{text} Any key keeps going."
        self.app.invalidate()

    def emphasise(self, fragments):
        """Pick out these bits of Chinese (the day's grammar patterns) in the Grammar section."""
        found = sorted(fragments, key=len, reverse=True)
        self.emphasis = re.compile("|".join(map(re.escape, found))) if found else None

    def loading(self, job):
        """The section waits for this job, or, with None, no longer. Waiting does not count as study time."""
        if job:
            self.wait_began, self.waiting = self.clock(), job
            self.material_view.top = 0
        elif self.waiting:
            waited = self.clock() - self.wait_began
            self.began, self.entered, self.waiting = self.began + waited, self.entered + waited, None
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
        """The last screen. :ignore here leaves a part of the lesson out of the timing (on_ignore)."""
        actions = [("Enter", "close")] + ([(":ignore", "leave a part's time out")] if self.on_ignore else [])
        while True:
            self.prompt = self.last_prompt = Prompt("Press Enter to close", "All done. Press Enter to close", actions)
            self.app.invalidate()
            answer = self.answers.get()
            if not (self.on_ignore and answer.strip().lower() == ":ignore"):
                return
            self.on_ignore(self.inp, self.out)

    def _exit(self):
        if self.app.is_running and not self.app.future.done():
            self.app.exit()

    async def _tick(self):
        """Redraw when the clock on screen changes, and only then, so a selection is left alone."""
        import asyncio  # noqa: PLC0415
        shown = None
        while True:
            now = (self._times(), self._busy_text(), self._material_clock())
            if now != shown:
                shown = now
                self.app.invalidate()
            await asyncio.sleep(0.5)

    # -- answering
    def _accept(self, buffer):
        text = " ".join(buffer.text.split("\n")).strip()
        if text == ":help":
            self.toggle_help() if self.viewed is not self.help_view else None
            return False
        if self.tutor and (self.viewed is self.tutor_view or question(text)):
            if self.viewed is self.tutor_view and text and not question(text):
                self.ask_tutor(text)
            elif question(text):
                self.ask_tutor(question(text))
            return False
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

    def on_screen(self):
        """The viewed section, or the overview while the section is still empty because it is being written."""
        if self.waiting and self.viewed is self.current and not self.current.lines:
            return self.material_view
        return self.viewed

    def toggle_material(self):
        if self.material_view:
            self.viewed = self.current if self.viewed is self.material_view else self.material_view
            self.material_view.top = 0

    def look(self, step):
        if self.viewed in (self.material_view, self.tutor_view, self.help_view):
            self.viewed = self.current
            return
        near = self.visible_sections()
        at = near.index(self.viewed) + step
        if 0 <= at < len(near):
            self.viewed = near[at]
            if self.viewed is not self.current and self.viewed.top is None:
                self.viewed.top = 0

    def scroll(self, rows):
        first, last, _ = self.on_screen().first_row(self.body.width, self.body.height)
        self.on_screen().top = max(0, min(last, first + rows))

    def section_text(self):
        return original("\n".join(self.viewed.content())).strip("\n")

    def send(self, text):
        """To the terminal's clipboard (OSC 52). Whether the terminal took it is unknown."""
        data = base64.b64encode(text.encode()).decode()
        self.app.output.write_raw(f"\x1b]52;c;{data}\x07")
        self.app.output.flush()

    def copy(self):
        self.send(self.section_text())
        self.note = f"Sent {self.viewed.title} to the clipboard. Nothing to paste? Use ^T instead."

    def copy_selection(self):
        """Letting go of the mouse: copy what was dragged over, like Claude Code. A plain click selects nothing."""
        chosen = self.selection.text(self.on_screen().rows(self.body.width)[0]) if self.selection else ""
        if not chosen.strip():
            self.selection = None
            return
        self.send(chosen)
        shown = chosen.replace("\n", " ")
        self.note = f"Copied: {shown[:40]}{'…' if len(shown) > 40 else ''}"

    def show(self, section):
        """A click on a tab: look at that section, or go back to the lesson."""
        if section is self.current:
            self.viewed, self.current.top = self.current, None
        else:
            self.viewed = section
            if section.top is None:
                section.top = 0

    def click_key(self, key):
        """What a click on a key in the bottom bar does, or None."""
        actions = {"Enter": lambda: self.buffer.validate_and_handle(), "Esc": self.back, "Tab": self.toggle_material,
                   "^C": self._stop, STOP_KEYS: self._stop, "^Y": self.copy, "^R": self.text_view, "^T": self.toggle_tutor, "^G": self.toggle_help,
                   "^P": lambda: self.look(-1), "^N": lambda: self.look(1), "↑": lambda: self.scroll(-1), "↓": lambda: self.scroll(1),
                   "^B": lambda: self.scroll(-max(1, self.body.height - 2)), "^F": lambda: self.scroll(max(1, self.body.height - 2))}
        if key in actions:
            return actions[key]
        if key in ("?word", "word"):
            return lambda: self.buffer.insert_text("?" if key == "?word" else "")
        if self.prompt is not None and key not in ("Enter",):
            return lambda: self.prompt is not None and self._answer(key)  # "!", "?", "ok", "s", "r", "y"...
        return None

    def toggle_help(self):
        self.viewed = self.current if self.viewed is self.help_view else self.help_view
        if self.viewed is self.help_view:
            self.help_view.top = 0
        else:
            self.current.top = None

    def toggle_tutor(self):
        if self.tutor_view:
            self.viewed = self.current if self.viewed is self.tutor_view else self.tutor_view
            if self.viewed is self.current:
                self.current.top = None

    def ask_tutor(self, asked):
        """Ask in the background, so the screen stays alive; the answer appears in the tutor's section."""
        view = self.tutor_view
        self.viewed, view.top = view, None
        if view.thinking:
            self.note = "The tutor is still answering. Ask again in a moment."
            return
        shown = self.current.content()[-25:]
        screen = original("\n".join(shown + ([self.last_prompt] if self.last_prompt else [])))
        view.unread = len(view.lines)
        view.lines += ["", "❓ " + clean(asked)]
        view.thinking = True

        def work():
            answer = self.tutor.ask(asked, screen, self.current.title, open_question=self.exercise_open)
            lines = clean(answer).split("\n")
            view.lines += ["🦉 " + lines[0], *("   " + line for line in lines[1:])]
            view.thinking = False
            self.app.invalidate()
        threading.Thread(target=work, daemon=True).start()

    def back(self):
        """Esc: back to the lesson. In the lesson itself, twice within ESC_SECONDS stops it, like :q."""
        if self.viewed is not self.current:
            self.viewed, self.current.top = self.current, None
            return
        if self.clock() - self.esc_pressed < ESC_SECONDS:
            self.esc_pressed = float("-inf")
            self._stop()
            return
        self.esc_pressed = self.clock()
        self.note = "Press Esc again to stop the lesson."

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
    def _width(self):
        return self.app.output.get_size().columns

    def _times(self):
        now = self.wait_began if self.waiting else self.clock()
        spent = int((self.current.seconds + now - self.entered) / 60)
        planned = self.plan_minutes.get(self.current.key)
        section = f"{spent}/{planned} min" if planned else f"{spent} min"
        total = f"total {int((now - self.began) / 60)}" + (f"/{self.session_minutes}" if self.session_minutes else "")
        return section, total

    def _tabs(self):
        section, total = self._times()
        item = f"{self.progress[0]}/{self.progress[1]}" if self.progress else ""
        planned = self.plan_minutes.get(self.current.key)
        late = planned and int(section.split("/")[0]) > planned
        left, keys = [], list(self.sections)
        for s in self.sections.values():
            go = (lambda s=s: self.show(s)) if s.lines or s is self.current else None
            if s is self.viewed:
                left.append(clicked(f"class:section.{s.key}", f" {s.emoji} {s.title} ", go))
            elif s is self.current:
                left.append(clicked("class:tab.late", f" {s.emoji} {s.title} ", go))
            elif s.lines:
                left += [clicked("class:tabs", f" {s.emoji}", go), clicked("class:tab.done", "✓ ", go)]
            elif keys.index(s.key) > keys.index(self.current.key) and self.plan_minutes.get(s.key, s.key == "finish"):
                left.append(("class:tabs", f" {s.emoji} "))
        if self.tutor_view:
            mine = self.viewed is self.tutor_view
            left.append(clicked("class:section.tutor" if mine else "class:tabs", " 🦉 Tutor " if mine else " 🦉 ", self.toggle_tutor))
        mine = self.viewed is self.help_view
        left.append(clicked("class:section.help" if mine else "class:tabs", " ❔ Help " if mine else " ❔ ", self.toggle_help))
        room = self._width() - fragment_list_width(left)
        time_used = ("class:tab.late" if late else "class:tabs", section)
        written = []
        if self.material and self.material.busy():
            written = [[("class:busy", "⏳ {}/{}".format(*self.material.progress()))]]
        right = written + [[("class:tab.item", item)]] * bool(item) + [[time_used], [("class:tabs", total)]]
        while right:  # on a narrow screen the total goes first, then everything
            pieces = [piece for n, part in enumerate(right) for piece in [("class:tabs", " · ")] * bool(n) + part]
            if fragment_list_width(pieces) + 2 <= room:
                return left + [("class:tabs", " " * (room - fragment_list_width(pieces) - 1)), *pieces, ("class:tabs", " ")]
            right.pop() if len(right) > 1 else right.clear()
        return left + [("class:tabs", " " * room)]

    def _material_clock(self):
        """Changes every second while the overview is open and something is being written."""
        return int(self.clock()) if self.viewed is self.material_view and self.material and self.material.busy() else 0

    def _busy_text(self):
        if self.prompt is not None:
            return ""
        if self.stopping:
            return "⏳ Stopping after this step. Ctrl-C again leaves right now."
        if self.waiting:
            done = f"{self.waiting.done()}/{self.waiting.steps}"
            return f"⏳ Qwen is still writing this section ({done}). It opens by itself... {int(self.clock() - self.wait_began)} s"
        asked = self.last_prompt is not None and ("!", "bad item") in self.last_prompt.actions
        waited = int(self.clock() - self.busy_since)
        return ("⏳ Checking your answer..." if asked else "⏳ Working...") + (f" {waited} s" if waited >= 2 else "")

    def _ask_rows(self):
        width, prompt = self._width() - 1, self.prompt
        if self.note:
            text, style = self.note, "class:note"
        elif self.viewed is self.material_view:
            text, style = f"Tab or Esc returns to {self.current.title}.", "class:note"
        elif self.viewed is self.help_view:
            text, style = f"Esc or ^G returns to {self.current.title}.", "class:note"
        elif self.viewed is self.tutor_view:
            text, style = ("⏳ The tutor is thinking..." if self.tutor_view.thinking else
                           f"Ask the tutor. Esc returns to {self.current.title}."), "class:ask"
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
        if self.viewed is self.tutor_view:
            actions = [("Enter", "ask"), ("Esc", "back to the lesson")]
        else:
            actions = [("Esc", "back to the lesson")] if back else list(self.prompt.actions) if self.prompt is not None else [("^C", "stop")]
        actions = [(STOP_KEYS, "stop") if pair == STOP else pair for pair in actions]
        full = pack(actions, self._width(), click=self.click_key)
        sends = self.enter_does(self.buffer.text, actions) if self.viewed is self.current else None
        if sends:  # only what applies to what was typed; the bar keeps its height
            shown = pack([("Enter", sends)] + [pair for pair in actions if pair[1] == "stop"], self._width(), click=self.click_key)
            full = shown + [[]] * (len(full) - len(shown))
        keys = APP_KEYS + [MATERIAL_KEY] * bool(self.material) + [TUTOR_KEY] * bool(self.tutor) + [HELP_KEY]
        return full + pack(keys, self._width(), click=self.click_key)

    def enter_does(self, typed, actions):
        """What Enter will do with what was typed, or None when nothing is typed or this is a choice (y/N...)."""
        text = typed.strip()
        if text and tuple(actions) == YES_NO:  # y or yes means yes, anything else no
            return "yes" if text.lower() in ("y", "yes") else "no"
        enter = dict(actions).get("Enter")
        if not text or enter not in ("skip", "continue"):
            return None
        labels = dict(actions)
        if self.tutor and question(text):
            return "ask the tutor"
        if text == ":help":
            return "show help"
        if text.lower() == ":ignore" and any(meaning == "stop" for meaning in labels.values()):
            return "don't count this part's time"
        if text == ":q" and any(meaning == "stop" for meaning in labels.values()):
            return "stop"
        if text in ("?", "？") and labels.get("?") in ("show pinyin", "hide pinyin"):
            return labels["?"]
        if text == "!" and labels.get("!") == "bad item":
            return "flag bad item"
        if "ok" in labels and squash(text) in {squash(x) for x in NO_CHANGE}:
            return "already correct"
        looks = "look up" in labels.values()
        if looks and (text[:1] in ("?", "？") or (("word" in labels or enter == "continue") and CHINESE.search(text))):
            return "look up"
        return "continue" if enter == "continue" else "answer"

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
            VSplit([Window(FormattedTextControl([("class:ask", "▶ ")]), width=2, dont_extend_width=True), entry]),
            Window(**rows(self._bar_rows), style="class:bar"),
        ]), focused_element=entry)

    def _keys(self):
        kb = KeyBindings()

        def bind(*names, **how):
            def wrapper(fn):
                def run(event):
                    noticed = self.note.startswith("⏰")
                    self.note, self.selection = "", None
                    self.stir(noticed)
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
        bind("tab")(self.toggle_material)
        bind("c-r")(self.text_view)
        bind("c-t")(self.toggle_tutor)
        bind("c-g")(self.toggle_help)

        bind("escape", eager=True)(self.back)  # at once, instead of waiting for an Alt combination
        return kb
