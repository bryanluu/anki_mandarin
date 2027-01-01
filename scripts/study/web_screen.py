"""The lesson in a browser: a fourth screen next to the full-screen app, plain mode and Telegram.

Like `tui.StudyApp` and `telegram_chat.Chat`, a `WebScreen` gives the lesson `inp`, `out`, `plan`,
`section`, `emphasise`, `loading` and `notice`, so the lesson itself does not change.

Everything the lesson shows becomes an *event*, a small dict that can be sent as JSON:

    {"type": "line", "section": "reading", "spans": [["who", "王静："], ["", "你好"]]}
    {"type": "prompt", "id": 3, "text": "Your answer", "actions": [["Enter", "skip"]], "choices": ["A", "B"]}

Events go to every `listener` (the web server adds one per open browser tab) and into `events`, the
whole lesson so far. A tab that connects late, or reloads, is sent `events` first, so it sees the same
page as the others. Answers come back through `answer(id, text)`; an answer to a question that is no
longer asked (another tab answered it first) is ignored.
"""
import contextlib
import queue
import re
import sys
import threading
import time

import names
from prompts import ASLEEP, GONE, STOP, Prompt
from telegram_chat import RULE, choices_for, help_lines
from tui import Capture, _paint
from tutor import question, still_open

ICONS = {"b": "⏸️", "p": "☕"}   # keys whose button shows an icon (as in Telegram)


def spans(line, emphasis=None):
    """A line as [[style, text], ...]: the app's colours by name ("who", "pinyin", "blank"...), with
    runs of the same style joined. The browser turns each style into a CSS class."""
    styles = _paint(line, names.pattern(), emphasis)
    out = []
    for style, char in zip(styles, line):
        name = style.removeprefix("class:")
        if out and out[-1][0] == name:
            out[-1][1] += char
        else:
            out.append([name, char])
    return out


def name_styles(question):
    """The names in a question's texts and the style each has in the lesson: a speaker's colour ("who2"), else
    "name". The page draws a question from its data, so it marks them with this."""
    texts = [question.get("q"), question.get("sentence"), *question.get("options", []), *question.get("parts", []),
             *question.get("pieces", []), *(line["zh"] for line in question.get("lines", []))]
    found = {}
    for text in filter(None, texts):
        for style, piece in spans(text):
            if style == "name" or style.startswith("who"):
                found[piece.strip().removesuffix("：")] = style
    return found


def keys(actions):
    """A prompt's keys as buttons: [{"label", "send"}]. Typed keys ("word", "?word") get none."""
    buttons = []
    for key, what in actions:
        if key in ("word", "?word"):
            continue
        first = key.split("/")[0]
        if (key, what) == STOP:
            buttons.append({"label": "⏹ stop", "send": ":q", "key": ":q"})
        elif first == "Enter":
            buttons.append({"label": what, "send": "", "key": "Enter"})
        else:
            buttons.append({"label": f"{ICONS.get(first, '')} {what}".strip(), "send": first, "key": first})
    return buttons


# The lines the page draws itself: the Anki step's plan (AnkiStep) and the results (Results). Anything else printed
# there, such as a warning about the limits, the whole lesson's score or time that isn't counted, is shown as text.
DRAWN = {
    "plan": re.compile(r"\s*$|⏱️|\s+(Speed:|Due today:|Estimated time|\d+ reviews would not fit)"
                       r"|⏰|Time to start|\s+⏲️|\s+About \d+ reviews|🔄 Synced"),
    "results": re.compile(r"\s*$|🔥 Warm-up:|🎯 Result:|\s+[✅❌🟡] .+: \d+/\d+$|\s+🚩 Flagged as bad items|⏱️ Time"
                          r"|\s+\S+ .+: \d+ min \((?!🚫)|\s+Total: "),
}


class WebScreen:
    def __init__(self, clock=time.time):
        self.clock = clock
        self.events = []                  # the lesson so far, for a tab that connects late
        self.listeners = []               # functions called with each new event (from any thread)
        self.answers = queue.Queue()      # the sleep timer also puts ASLEEP here
        self.asking = None                # the id of the question being asked, or None
        self.next_id = 0
        self.key, self.emphasis = None, None
        self.lines = []                   # this question's lines, as the lesson wrote them (for its choices)
        self.choices = []
        self.transcript = []              # plain text, for the tutor
        self.tutor = None
        self.lookup = None                # the lesson's Lookup: selected text is looked up with it
        self.stopping = False             # /stop while the lesson is busy: the next question stops it
        self.slept = False
        self.active_at = clock()          # your last answer, click or "I'm here": the sleep timer watches it
        self.noticing = False             # "Still there?" shows
        self.lock = threading.Lock()
        self.material = None              # the Generation writing the lesson in the background
        self.written = None               # what the page was last told about it
        self.material_lock = threading.Lock()
        self.solution = ""                # the answer to the question asked, for the dictation check; never sent
        self.exercise_open = False        # a question is waiting for its answer (from its data to its result)
        self.held = None                  # a part set by `drawn` (the Anki plan, the results), until it ends
        self.slips = []                   # dictation slips fixed on the page, for the run's log
        self.pacer = None                 # the lesson's Pacer (it sets this): Pause stops its clock
        self.paused = None                # {"auto", "at"} while paused, for a tab that connects then
        self.results_last = True          # the lesson shows the Anki review before the results

    # -- events
    def emit(self, event):
        with self.lock:
            self.events.append(event)
            listeners = list(self.listeners)
        for listener in listeners:
            listener(event)

    def listen(self, listener):
        """Add a listener and return the events so far, for it to send first. Under the lock, so no
        event can fall between the two."""
        with self.lock:
            self.listeners.append(listener)
            return list(self.events)

    def forget(self, listener):
        with self.lock:
            if listener in self.listeners:
                self.listeners.remove(listener)

    # -- what the lesson calls, from its own thread
    def out(self, text=""):
        self.transcript.append(str(text))
        data = getattr(text, "data", None) or {}
        for kind, value in data.items():   # a question or a result, as values
            if kind in ("question", "result", "word", "grammar", "item"):
                found = name_styles(value) if kind == "question" else None
                extra = {"names": found} if found else {}
                self.emit({**value, **extra, "type": kind, "section": self.key})   # the screen's section, last: it wins
        self.exercise_open = still_open(text, self.exercise_open)   # hints, not the answer, until its result
        if "check" in data:
            self.solution = data["check"].get("solution") or ""
        if "result" in data:
            self.solution = ""
        tag = ("question" if "question" in data else "result" if "result" in data else "item" if "item" in data
               else data.get("part"))
        for line in getattr(text, "short", str(text)).split("\n"):
            self.add(line, tag)

    def add(self, line, tag=None):
        line = line.rstrip()
        if RULE.match(line):
            return
        self.lines.append(line)
        event = {"type": "line", "section": self.key, "spans": spans(line, self.emphasis if self.key == "grammar" else None)}
        part = (self.held if self.held and DRAWN[self.held].match(line) else None) or tag
        if part:
            event["part"] = part
        self.emit(event)

    @contextlib.contextmanager
    def drawn(self, part):
        """Lines printed inside that the page draws from data (DRAWN[part]) are tagged `part`, and left out
        there; the rest (warnings, what changed, notes) still show."""
        self.held = part
        try:
            yield
        finally:
            self.held = None

    def inp(self, prompt=""):
        prompt = prompt if isinstance(prompt, Prompt) else Prompt(prompt, prompt.strip())
        if self.stopping and STOP in prompt.actions:
            self.stopping = False
            return ":q"
        while True:
            self.choices = choices_for(prompt.actions, self.lines, self.choices)
            self.lines = []
            with self.lock:
                self.next_id += 1
                asked = self.asking = self.next_id
            self.emit({"type": "prompt", "id": asked, "section": self.key, "text": prompt.short.strip(),
                       "actions": [list(a) for a in prompt.actions], "buttons": keys(prompt.actions),
                       "choices": self.choices, "data": prompt.data})
            answer = self.answers.get()
            self.asking = None
            if answer in (ASLEEP, GONE):
                self.slept = True
                self.emit({"type": "answered", "id": asked, "text": None})
                self.noticing = False
                self.emit({"type": "notice", "text": None})
                return answer
            self.emit({"type": "answered", "id": asked, "text": answer})
            self.transcript.append(prompt + answer)
            if answer.strip() in (":help", "/help"):
                self.emit({"type": "help", "lines": help_lines()})
            elif (q := question(answer)) and self.tutor:
                self.ask_tutor(q)
            else:
                return answer

    def learn_time(self, total, key, seconds, running):
        """The learn-time clock (lesson_flow.Pacer.tell): seconds that count today and in this section. The page
        counts on from there while it runs."""
        self.emit({"type": "clock", "total": total, "key": key, "seconds": seconds, "running": running,
                   "at": self.clock()})

    def plan(self, minutes, session_minutes):
        self.emit({"type": "plan", "minutes": dict(minutes), "session": session_minutes})

    def section(self, key):
        if key != self.key:
            self.key = key
            self.emit({"type": "section", "key": key})

    def emphasise(self, fragments):
        found = sorted(fragments, key=len, reverse=True)
        self.emphasis = re.compile("|".join(map(re.escape, found))) if found else None

    def loading(self, job):
        self.emit({"type": "loading", "job": {"key": job.key, "emoji": job.emoji, "title": job.title} if job else None})

    def material_changed(self):
        """Generation.on_change: each part's state and steps, like the terminal app's 📦 overview. Called for
        every line Qwen's writing prints, so only a change of state, step or problem is sent; the page counts
        the seconds itself."""
        material = self.material
        if material is None:
            return
        with self.material_lock:
            jobs = [{"key": j.key, "emoji": j.emoji, "title": j.title, "state": j.state, "done": j.done(),
                     "steps": j.steps, "seconds": round(material.seconds(j)), "problems": list(j.problems)}
                    for j in list(material.jobs.values())]
            now = [(j["state"], j["done"], j["problems"]) for j in jobs]
            if now == self.written:
                return
            self.written = now
            done, total = material.progress()
            self.emit({"type": "material", "done": done, "total": total, "jobs": jobs})

    def notice(self, text):
        """The sleep timer's warning: the page shows it with "I'm here" and "Stop the lesson"."""
        self.noticing = bool(text)
        self.emit({"type": "notice", "text": text})

    # -- what the browser sends (the server calls these)
    def answer(self, prompt_id, text):
        """An answer to question `prompt_id`. False if that question is no longer asked."""
        with self.lock:
            if prompt_id != self.asking:
                return False
            self.asking = -1             # taken: a second tab's answer to it is refused
        self.active_at = self.clock()
        self.answers.put(text)
        return True

    def here(self):
        """"I'm here" on the sleep timer's notice, or any tap or key on the page (at most every 30 s). Only
        a notice that shows is taken away, so the kept events don't fill up with taps."""
        self.active_at = self.clock()
        if self.noticing:
            self.noticing = False
            self.emit({"type": "notice", "text": None})

    def gone(self):
        """"Stop the lesson" on the notice: stops like the sleep timer, and the wait is a break."""
        self.noticing = False
        self.emit({"type": "notice", "text": None})
        if self.asking not in (None, -1):
            self.asking = -1
            self.answers.put(GONE)

    def pause(self, auto=False, ago=0.0):
        """Pause from the page (auto: the page was hidden, `ago` seconds ago): the clocks stop
        and the time is a break, until resume(). Every tab shows the pause screen."""
        ago = min(max(0.0, float(ago or 0)), 3600.0)
        if self.pacer is None or self.paused or not self.pacer.take_break(ago):
            return
        self.paused = {"auto": bool(auto), "at": time.time() - ago}
        self.emit({"type": "pause", "paused": True, **self.paused})

    def resume(self):
        """Resume on the pause screen (any tab): the clocks run again, and the sleep timer starts afresh."""
        self.active_at = self.clock()
        if self.paused is None:
            return
        self.paused = None
        if self.pacer is not None:
            self.pacer.end_break()
        self.emit({"type": "pause", "paused": False})

    def stop(self):
        """Stop the lesson like :q, now if a question waits, else at the next one."""
        if self.paused:   # its time is settled as a break when the run is logged
            self.paused = None
            self.emit({"type": "pause", "paused": False})
        with self.lock:
            waiting = self.asking not in (None, -1)
            if waiting:
                self.asking = -1
        if waiting:
            self.answers.put(":q")
        else:
            self.stopping = True

    def ask_tutor(self, asked):
        """The tutor's answer goes to every tab, with the question."""
        if not self.tutor:
            self.emit({"type": "tutor", "question": asked, "answer": "The tutor is there during a lesson."})
            return
        self.emit({"type": "tutor", "question": asked, "answer": None})      # "thinking..."
        reply = self.tutor.reply(asked, "\n".join(self.transcript[-30:]), self.key, open_question=self.exercise_open)
        self.emit({"type": "tutor", "question": asked, "answer": reply["answer"], "words": reply["words"],
                   **({"hints": True} if self.exercise_open else {})})

    def use_lookup(self, lookup):
        """The lesson's Lookup: the page looks up what's selected, and its ticks choose the cards to make."""
        self.lookup = lookup
        lookup.ticks = True
        lookup.shown = lambda text, result: self.emit({"type": "lookup", "text": text, "result": result})

    def look_up(self, text):
        """Selected text, looked up: every tab gets "looking..." (result None), then the result."""
        text = " ".join(str(text).split())[:60]
        if not self.lookup:
            self.emit({"type": "lookup", "text": text, "result": {"kind": "none", "text": text,
                                                                  "note": "Look-up works during a lesson."}})
            return
        self.emit({"type": "lookup", "text": text, "result": None})
        self.emit({"type": "lookup", "text": text, "result": self.lookup.ask(text, self.key)})

    def check_dictation(self, text, against_solution=False):
        """Characters in typed Chinese that may be dictation slips (dictation.slips): against the asked
        question's solution for an answer, else against the word list (the tutor, a typed look-up)."""
        from dictation import slips  # noqa: PLC0415
        text = str(text)[:200]
        found = slips(text, self.solution if against_solution else None)
        self.emit({"type": "dictation", "text": text, "slips": found})

    def slip(self, typed, picked):
        """A slip fixed on the page (款 -> 宽): kept for the run's log, never marked."""
        self.slips.append({"typed": str(typed)[:4], "picked": str(picked)[:4], "section": self.key})

    def keep(self, word, yes):
        """The "Make a card" tick of a looked-up word, for every tab."""
        if self.lookup and self.lookup.keep(word, yes):
            self.emit({"type": "kept", "word": word, "keep": bool(yes)})

    # -- what the server calls around a lesson
    def reset(self):
        """A new lesson starts: the page clears (for tabs that connect later too)."""
        with self.lock:
            self.events = []
        self.key, self.emphasis, self.stopping, self.slept, self.tutor = None, None, False, False, None
        self.lookup = None
        self.lines, self.choices, self.transcript = [], [], []
        self.solution, self.slips, self.exercise_open = "", [], False
        self.pacer, self.paused = None, None
        self.material, self.written = None, None
        self.emit({"type": "started"})

    def attach(self, tutor, material=None):
        """The lesson is ready, with this tutor and the Generation writing it (None: written already).
        Returns the screen, for ai_lesson.main."""
        self.tutor, self.material, self.written = tutor, material, None
        if material is not None:
            material.on_change = self.material_changed
            self.material_changed()
        return self

    def run(self, lesson):
        """Run lesson(self). A stray print lands in the lesson."""
        stdout = sys.stdout
        sys.stdout = Capture(self.out)
        try:
            return lesson(self)
        finally:
            sys.stdout = stdout

    def ended(self, text):
        self.emit({"type": "ended", "text": text, "slept": self.slept})
