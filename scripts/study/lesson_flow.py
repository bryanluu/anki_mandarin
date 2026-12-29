"""The guided lesson: one section at a time, with timing (step 5b of 6).

Everything is generated before this runs. Here each section is shown, you press Enter to move on,
and the time each one took is recorded, so the Anki review at the end can fit the time that is left.
"""
import contextlib
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils.pos_labels import LABELS  # noqa: E402
from anki_inject import add_cards, plan_anki, space_pinyin, sync_anki  # noqa: E402
from exercises import ask_items, finish_run, log_run, new_run, summarize, text_items, with_bags  # noqa: E402
from grammar_notes import fragments  # noqa: E402
from lesson_text import grammar_forms, grammar_markers  # noqa: E402
from lookup import Lookup, lookup_query  # noqa: E402
from anki_inject import norm  # noqa: E402
from prompts import ASLEEP, GONE, STOP, YES_NO, Prompt, with_data  # noqa: E402
from resume import Place  # noqa: E402

RULE = "━" * 34
# key, emoji, title, planned minutes. The warm-up gets a minute per item, so 0 when nothing is due.
PLAN = [("intro", "🎓", "Intro", 1), ("warmup", "🔥", "Warm-up", 0), ("reading", "📖", "Reading", 6), ("words", "🆕", "New words", 8), ("grammar", "📐", "Grammar", 4),
        ("practice", "✏️", "Practice", 8)]
SESSION_MINUTES = 55
ANKI_MIN, ANKI_MAX = 10, 40
AWAY_AFTER = 10 * 60  # plain mode: seconds on one question; beyond this it is a break, not study time
# The sleep timer: seconds with no sign of you, then a notice, then a stop. 10 minutes covers every answer
# logged up to December 2026 (median 1.4 min; comprehension questions, with the reading, up to 10.2).
WARN_AFTER, STOP_AFTER = 8 * 60, 10 * 60
IGNORE = ":ignore"  # typed at any question: don't count the current section's time
TITLES = {**{k: t for k, _, t, _ in PLAN}, "anki": "The Anki review", "finish": "Results"}


def sleep_notice():
    return f"⏰ Still there? In {(STOP_AFTER - WARN_AFTER) / 60:.0f} minutes the lesson stops and saves your place."


def welcome_back():
    return f"👋 Welcome back! The sleep timer starts again ({STOP_AFTER / 60:.0f} minutes)."
WARMUP_ITEM_MINUTES = 1


class Quit(Exception):
    pass


class Pacer:
    """Times the sections and does the Enter-to-continue pauses."""

    def __init__(self, inp=input, out=print, clock=time.time, pause=True, screen=None):
        self.inp, self.out, self.clock, self.pause, self.screen = inp, out, clock, pause, screen
        self.seconds, self._open = {}, None
        self.away = {}  # breaks per section: time beyond AWAY_AFTER on one question. Kept in seconds, not counted
        self.asleep = False  # the sleep timer stopped the lesson
        self.ignored = []    # sections whose time you said not to count (:ignore); kept in the log, not counted
        self.tick = 1.0      # how often the sleep timer looks
        self.lookup = None  # a Lookup: "?word" (or bare Chinese) at a pause looks it up
        self.earlier = 0.0   # seconds studied earlier the same day (a lesson continued)
        self.paused = None   # (section, since) while you've paused the lesson: that time is a break
        self.break_ended = 0.0   # when the last pause ended: a pause dated back never reaches before it
        self.lock = threading.Lock()   # pause and resume come from the screen's thread
        if screen is not None and hasattr(screen, "pacer"):
            screen.pacer = self   # the web page's Pause reaches the clock here

    def show(self, key):
        """Tell the full-screen app, if there is one, which section the next lines belong to."""
        if self.screen:
            self.screen.section(key)

    def start(self, key):
        self.stop(tell=False)
        self.show(key)
        self._open = (key, self.clock())
        with self.lock:
            if self.paused:
                self.paused = (key, self._open[1])   # still paused: the new section's time is the break now
        self.tell()

    def stop(self, tell=True):
        self.settle()
        if self._open:
            key, began = self._open
            self.seconds[key] = self.seconds.get(key, 0) + (self.clock() - began)
            self._open = None
            if tell:
                self.tell()

    def take_break(self, ago=0.0):
        """You've paused the lesson: the clock stops, and the time until end_break() is a break in this section.
        `ago`: it began that many seconds ago (a page that was hidden), but not before the section or the last
        pause did, so no time is a break twice."""
        with self.lock:
            if self.paused:
                return False
            since = max(self.clock() - max(0.0, ago), self.break_ended, self._open[1] if self._open else 0.0)
            self.paused = (self._open[0] if self._open else None, since)
        self.tell()
        return True

    def end_break(self, tell=True):
        """Back from a pause: its time goes to the section's breaks (away), and the clock runs again."""
        with self.lock:
            if not self.paused:
                return False
            self.settle_locked()
            self.paused = None
            self.break_ended = self.clock()
        if tell:
            self.tell()
        return True

    def settle(self):
        with self.lock:
            self.settle_locked()

    def settle_locked(self):
        """The pause so far, added to its section's breaks; it goes on from now (with no section)."""
        if self.paused:
            key, since = self.paused
            if key:
                self.away[key] = self.away.get(key, 0) + (self.clock() - since)
            self.paused = (None, self.clock())

    def paused_seconds(self, key):
        """The pause going on in this section, not counted yet."""
        paused = self.paused
        return self.clock() - paused[1] if paused and paused[0] == key else 0.0

    def untimed(self, write):
        """`write` (a call to Qwen), with the clock stopped while it runs: waiting for Qwen to mark an answer or
        write a question is not study time. The section goes on being timed afterwards."""
        def call(*args, **kwargs):
            running = self._open[0] if self._open else None
            self.stop()
            try:
                return write(*args, **kwargs)
            finally:
                if running:
                    self._open = (running, self.clock())   # not start(): the screen stays on its section
                    self.tell()
        return call

    def learned(self, key=None):
        """Seconds that count, so far: of one section, or of the whole day (with any earlier part)."""
        keys = [key] if key else list({*self.seconds, *([self._open[0]] if self._open else [])})
        total = 0.0
        for k in keys:
            if k in self.ignored:
                continue
            now = self.clock() - self._open[1] - self.paused_seconds(k) if self._open and self._open[0] == k else 0.0
            total += max(0.0, self.seconds.get(k, 0) + now - self.away.get(k, 0))   # the section's time, breaks left out
        return total + (0 if key else self.earlier)

    def tell(self):
        """Tell a screen with a clock (the web page) the learn time, and whether it is running: it isn't while
        Qwen writes, during a break, or between sections."""
        if hasattr(self.screen, "learn_time"):
            key = self._open[0] if self._open else None
            self.screen.learn_time(round(self.learned()), key, round(self.learned(key)) if key else 0,
                              bool(key) and key not in self.ignored and not self.paused)

    def wait(self, prompt="Press Enter to continue", section=None, pinyin=None):
        """Wait for Enter. A word typed here is looked up (with or without ?), then it waits again.
        With `pinyin`, a bare ? calls it (it shows what was just read, with pinyin)."""
        if not self.pause:
            return
        actions = [("Enter", "continue"), *([("?", "show pinyin")] if pinyin else []),
                   *([("?word", "look up")] if self.lookup else []), STOP]
        before = ""
        while True:
            try:
                answer = self.inp(Prompt(f"\n   ⏎ {before}{prompt} (:q stops the lesson) ", before + prompt, actions))
            except EOFError:
                raise Quit
            if answer.strip() == ":q":
                raise Quit
            if pinyin and answer.strip() in ("?", "？"):
                pinyin()
                before = "↩️ "
                continue
            query = lookup_query(answer, {"kind": "pause"}) if self.lookup else None
            if query is None:
                return
            self.lookup(query, {"kind": "pause", "section": section})
            before = "↩️ "

    def timed(self, inp):
        """inp, with breaks marked as away in the section (its time still has them all, for stats; planning
        leaves them out). Not in the Anki block, where the wait for Enter is the review itself.

        With a screen that can (the app, the Telegram chat), a sleep timer: after WARN_AFTER with no sign
        of you, a notice; after STOP_AFTER the lesson stops (":q") and that wait is a break. Plain mode cannot
        show a notice while it waits, so there a wait longer than AWAY_AFTER is a break, beyond AWAY_AFTER."""
        def ask(prompt=""):
            while True:
                answer = asked(prompt)
                if answer.strip().lower() != IGNORE:
                    return answer
                key = self._open[0] if self._open else None
                self.ignore(key)
                self.tell()
                self.out(f"\n   🚫 {TITLES.get(key, 'This part')}'s time won't count." if key else "\n   🚫 Nothing is being timed just now.")

        def asked(prompt=""):
            key = self._open[0] if self._open else None
            timer = key not in (None, "anki") and STOP in getattr(prompt, "actions", ()) and hasattr(self.screen, "active_at")
            began = self.clock()
            if timer:
                return self._with_timer(inp, prompt, key, began)
            try:
                return inp(prompt)
            finally:
                extra = self.clock() - began - AWAY_AFTER
                if extra > 0 and key not in (None, "anki"):
                    self.away[key] = self.away.get(key, 0) + extra
        return ask

    def _with_timer(self, inp, prompt, key, began):
        screen, done = self.screen, threading.Event()
        shown = time.time()
        screen.active_at = max(getattr(screen, "active_at", 0) or 0, shown)
        idle = {"seconds": 0.0}

        def watch():
            warned = False
            while not done.wait(self.tick):
                if self.paused:
                    screen.active_at = time.time()   # on a break: the sleep timer waits for you to resume
                    continue
                idle["seconds"] = time.time() - max(shown, screen.active_at)
                if idle["seconds"] >= STOP_AFTER:
                    screen.answers.put(ASLEEP)
                    return
                if idle["seconds"] >= WARN_AFTER and not warned:
                    screen.notice(sleep_notice())
                    warned = True
                elif idle["seconds"] < WARN_AFTER:
                    warned = False  # you were back: the next quiet spell gets its own notice
        threading.Thread(target=watch, daemon=True).start()
        try:
            answer = inp(prompt)
        finally:
            done.set()
        if answer not in (ASLEEP, GONE):
            return answer
        away = idle["seconds"] if answer == ASLEEP else self.clock() - began
        self.away[key] = self.away.get(key, 0) + away
        self.asleep = True
        self.tell()
        self.out(f"\n💤 Time's up: {STOP_AFTER / 60:.0f} minutes with no answer, so the lesson stopped. Your place is saved,"
                 " and the wait isn't counted as study time." if answer == ASLEEP else
                 "\n⏹ Lesson stopped. Your place is saved, and the time on this question isn't counted as study time.")
        return ":q"

    def counted(self, key):
        """Seconds of study in this section: its time without breaks, or none if it is not to count."""
        if key in self.ignored:
            return 0.0
        return max(0.0, self.seconds.get(key, 0) - self.away.get(key, 0))

    def ignore(self, key):
        """Don't count this section's time (it stays in the log)."""
        if key and key not in self.ignored:
            self.ignored.append(key)

    def lesson_minutes(self):
        return sum(self.counted(k) for k in self.seconds if k != "anki") / 60


def header(out, emoji, title, note="", keys="", data=None):
    """A section title. `keys` is the reminder of what can be typed, which the app has in its bottom bar.
    The app also draws the title as a coloured band, so it gets no lines around it. `data` goes to the web page
    (a reading's {"item": ...} starts its own page there)."""
    def text(*notes):
        note = " · ".join(n for n in notes if n)
        return f"{emoji}  {title}" + (f"   {note}" if note else "")
    out(Prompt(f"\n{RULE}\n{text(note, keys)}\n{RULE}", f"\n{text(note)}", data=data))


def plan_minutes(session_minutes=SESSION_MINUTES, warmup_items=0, done=()):
    """Planned minutes per section, with Anki taking whatever the session leaves."""
    plan = {k: m for k, _, _, m in PLAN}
    plan["warmup"] = warmup_items * WARMUP_ITEM_MINUTES
    plan.update({key: 0 for key in done})
    plan["anki"] = max(ANKI_MIN, session_minutes - sum(plan.values()))
    return plan


def intro(day, left, date, plan, session_minutes, pacer, out, place):
    pacer.start("intro")
    header(out, "🎓", f"HSK 4 lesson · {date}")
    out("Texts: " + ", ".join(s.id for s in day.sections))
    if place:
        begun = "earlier today" if place.lesson_date == date else f"on {place.lesson_date}"
        done = [title for key, _, title, _ in PLAN if key in ("reading", "words", "grammar") and not plan[key]]
        out(f"\n🔁 Continuing the lesson you began {begun}." + (f" Done: {', '.join(done)}." if done else "")
            + (f" Questions answered: {len(place.records)}." if place.records else ""))
        out("   To begin again from the start, use --restart.")
    out(f"\n🆕 New words ({len(day.new_words)}):")
    for w in day.new_words:
        out(f"   {w['word']}  {w['pinyin']}  {'/'.join(w['pos'])}  {w.get('english', '')}")
    if day.known_words:
        out(f"\n✅ Already in your deck and in today's texts: {len(day.known_words)} words")
    for warning in day.warnings:
        out(f"⚠️ {warning}")
    out(f"\n📅 Plan (about {session_minutes} min):")
    for key, emoji, title, _ in PLAN:
        if plan[key]:
            out(f"   {emoji} {title}  {plan[key]} min")
    out(f"   🗂️ Anki review  about {plan['anki']} min (adjusted to the time you actually use)")
    out(f"\n📈 After today: about {left} new words left in the lesson sources.")
    pacer.wait("Press Enter to start")


def warm_up(warmup, ask, pacer, out, place=None):
    """Items missed in earlier lessons. Nothing is shown when none are due. Once passed, the step "warmup"
    is logged, so a lesson continued later the same day skips it (`warmup.warmup_today`)."""
    items = (warmup or {}).get("items", [])
    if not items:
        return
    pacer.start("warmup")
    waiting = warmup.get("waiting", 0)
    header(out, "🔥", "Warm-up", f"{len(items)} missed earlier" + (f" · {waiting} more waiting" if waiting else ""),
           "! drops a bad item · :q stops")
    if not ask(items):
        raise Quit
    if place is not None:
        place.did("warmup")
    pacer.wait("Press Enter for the new material")


def reading(text_result, items, ask, pacer, out, place=None, look_back=False):
    """The readings. Those passed in an earlier run are only shown for looking back (in the app)."""
    place = Place("") if place is None else place
    texts = (text_result or {}).get("items", [])
    if not texts:
        out("\n📖 No readings today (they were not generated).")
        return
    started = False
    mcqs = [i for i in items if i["kind"] == "mcq"]
    for n, it in enumerate(texts, 1):
        done = place.has(f"reading:{it['section']}")
        if done and not look_back:
            out(f"\n✅ Reading {n}/{len(texts)} was done earlier ({it['section']})")
            continue
        if not done and not started:
            pacer.start("reading")
            started = True
        header(out, "📖", f"Reading {n}/{len(texts)}", it["section"] + (" · done earlier" if done else ""),
               data={"item": {"n": n, "total": len(texts), "title": it["section"], "kind": "text"}})
        from tui import know_speakers  # noqa: PLC0415 (here, so plain mode needs no full-screen app)
        know_speakers([t["speaker"] for t in it["dialogue"]])
        out((it.get("scene") + "\n") if it.get("scene") else "")
        for t in it["dialogue"]:
            out(f"   {t['speaker']}：{t['zh']}")
        mine = [] if done else place.left([m for m in mcqs if m.get("section") == it["section"]])
        if mine and not ask(mine):
            raise Quit
        out("\n💬 English")
        for t in it["dialogue"]:
            out(f"   {t['speaker']}：{t['en']}")
        if it["extra_words"]:
            out(f"\n   (words without a place in this dialogue: {', '.join(it['extra_words'])})")
        if not done:
            pacer.wait(f"Press Enter for text {n + 1}" if n < len(texts) else "Press Enter for the next section")
            place.did(f"reading:{it['section']}")


def section_of(day, word):
    """The id of the text a lesson word comes from."""
    return next((s.id for s in day.sections if word in s.words), None)


def word_data(card, n, total):
    """A new word's card as plain values, for the web page to draw."""
    return {"n": n, "total": total, "word": card["word"], "pinyin": space_pinyin(card["word"], card["pinyin"])[0],
            "meanings": [{"pos": LABELS[m["pos"]], "gloss": m["gloss"]} for m in card["meanings"]],
            "structure": card.get("structure") or "", "examples": [{"zh": e["zh"], "en": e["en"]} for e in card["examples"]],
            "note": card.get("note") or "", "context": list(card.get("context") or [])}


def negative_forms(grammar):
    """The words of a pair's other form (来不及 of 来得及/来不及), coloured apart from the first form's."""
    first = {alt for alts in grammar_markers(grammar, 0) for alt in alts}
    return sorted({alt for n in range(1, len(grammar_forms(grammar))) for alts in grammar_markers(grammar, n)
                   for alt in alts} - first)


def grammar_data(section, note, sounds, n=1, total=1):
    """A grammar point and its English note as plain values, for the web page to draw. `sounds` is
    [(fragment, pinyin)]: the pattern's words in order, the pinyin None where unknown."""
    g = section.grammar
    pattern = g.get("pattern")
    translations = note.get("translations", [])
    return {"n": n, "total": total, "name": g.get("name") or "", "pattern": pattern if pattern and pattern not in ("None", g.get("name")) else "",
            "text": section.id, "fragments": [w for w, _ in sounds], "sounds": [[w, p] for w, p in sounds if p],
            "negative": negative_forms(g),
            "meaning": note.get("meaning", ""), "structure": note.get("structure", ""), "usage": list(note.get("usage", [])),
            "examples": [{"zh": e, "en": translations[i] if i < len(translations) else ""} for i, e in enumerate(g.get("examples", []))],
            "other_uses": note.get("other_uses", "")}


def word_cards(day, cards, pacer, out, place=None, look_back=False):
    place = Place("") if place is None else place
    words = [w for w in day.new_words if w["word"] in cards]
    todo = [w for w in words if not place.has(f"words:{w['word']}")]
    if words and not todo and not look_back:
        out(f"\n✅ New words were done earlier ({len(words)} cards)")
        return
    if todo or not words:
        pacer.start("words")
    header(out, "🆕", "New words", f"{len(words)} cards")
    for i, w in enumerate(words, 1):
        if w not in todo and not look_back:
            continue
        c = cards[w["word"]]
        out(Prompt(f"\n🆕 {i}/{len(words)}   {c['word']}   {space_pinyin(c['word'], c['pinyin'])[0]}", progress=(i, len(words)),
                   data={"word": word_data(c, i, len(words))}))
        out("   " + "; ".join(f"{LABELS[m['pos']]}: {m['gloss']}" for m in c["meanings"]))
        if c.get("structure"):
            out(f"   🧱 {c['structure']}")
        for e in c["examples"]:
            out(f"   • {e['zh']} ({e['en']})")
        if c.get("note"):
            out(f"   💡 {c['note']}")
        if c.get("context"):
            out(f"   🏷️ {', '.join(c['context'])}")
        if w in todo:
            later = words[i]["word"] if i < len(words) else None
            pacer.wait(f"Press Enter for the next word: {later}" if later else "Press Enter to continue", section_of(day, w))
            place.did(f"words:{w['word']}")


def grammar(day, pacer, out, place=None, look_back=False, notes=None, known=None):
    """The day's grammar points. `notes` gives the English notes ({section id: note}) when called;
    `known` is the textbook's pinyin of its words, used before the note's."""
    known = known or {}
    place = Place("") if place is None else place
    points = [s for s in day.sections if s.grammar]
    if not points:
        return
    done = place.has("grammar")
    if done and not look_back:
        out("\n✅ Grammar was done earlier")
        return
    if done:
        pacer.show("grammar")
    else:
        pacer.start("grammar")
    found = (notes() if callable(notes) else notes) or {}
    header(out, "📐", "Grammar", "done earlier" if done else "")
    if hasattr(pacer.screen, "emphasise"):
        pacer.screen.emphasise({f for s in points for f in fragments(s.grammar)})
    for k, s in enumerate(points, 1):
        g, note = s.grammar, found.get(s.id) or {}
        pattern = g.get("pattern")
        sounds = [(w, known.get(w) or note.get("pinyin", {}).get(w)) for w in sorted(fragments(g), key=lambda w: (g.get("pattern") or g.get("name") or "").find(w))]
        out(Prompt(f"\n📐 {g.get('name')}" + (f"   {pattern}" if pattern and pattern != "None" and pattern != g.get("name") else "") + f"   ({s.id})",
                   data={"grammar": grammar_data(s, note, sounds, k, len(points))}))
        if any(p for _, p in sounds):
            out("   🔤 " + " · ".join(f"{w} {p}" for w, p in sounds if p))
        if note:
            out(f"   💬 {note['meaning']}")
            out(f"   🧩 {note['structure']}")
            for tip in note["usage"]:
                out(f"   • {tip}")
        translations = note.get("translations", [])
        for n, e in enumerate(g.get("examples", []), 1):
            out(f"   {n}. {e}" + (f" ({translations[n - 1]})" if n <= len(translations) else ""))
        if note.get("other_uses"):
            out(f"   🔀 {note['other_uses']}")
    def examples_with_pinyin():
        for s in points:
            note = found.get(s.id) or {}
            for n, (e, p) in enumerate(zip(s.grammar.get("examples", []), note.get("example_pinyin") or []), 1):
                out(f"   {n}. {e}\n      {p or '(no pinyin for this one)'}")
        if not any(any((found.get(s.id) or {}).get("example_pinyin") or []) for s in points):
            out("   (No pinyin for these examples.)")
    if not done:
        pacer.wait("Press Enter for practice", pinyin=examples_with_pinyin)
        place.did("grammar")


def timing_table(pacer, plan, out):
    out("\n⏱️ Time")
    rows = [(k, e, t) for k, e, t, _ in PLAN] + [("anki", "🗂️", "Anki review")]
    total = 0
    for key, emoji, title in rows:
        if key in pacer.seconds:
            minutes, away = pacer.seconds[key] / 60, pacer.away.get(key, 0) / 60
            if key in pacer.ignored:
                out(f"   {emoji} {title}: {minutes:.0f} min (🚫 not counted, plan {plan[key]})")
                continue
            total += minutes - away
            note = f"⏸️ {away:.0f} away, " if away >= 1 else ""
            out(f"   {emoji} {title}: {minutes:.0f} min ({note}plan {plan[key]}, {minutes - away - plan[key]:+.0f})")
    out(f"   Total: {total:.0f} min (plan {sum(plan[k] for k, _, _ in rows if k in pacer.seconds)})")
    if sum(pacer.away.values()) >= 60:
        out(f"   ⏸️ Breaks (over {AWAY_AFTER // 60} min on one question) are kept in the log but not counted.")


START_REVIEW = Prompt("\n   ⏎ Press Enter to start the review (p: pause first; a pause isn't timed) ",
                      "Press Enter to start the review", [("Enter", "start the review"), ("p", "pause first")])
PAUSED = Prompt("\n   ⏸️ Paused, and not timed. ⏎ Press Enter to start the review ", "Paused. Press Enter to start the review",
                [("Enter", "start the review")])
REVIEWING = Prompt("\n   ⏎ Press Enter when you have finished the review (p: pause; b: finished after a break; its time won't count) ",
                   "Press Enter when you have finished the review",
                   [("Enter", "review finished"), ("p", "pause"), ("b", "finished after a break")])
REVIEW_PAUSED = Prompt("\n   ⏸️ Paused, and not timed. ⏎ Press Enter to go on with the review ", "Paused. Press Enter to go on",
                       [("Enter", "go on")])


def drawn(screen, part):
    """Lines the web page draws from data (`part`: "plan", "results"); other screens print them as ever."""
    return screen.drawn(part) if hasattr(screen, "drawn") else contextlib.nullcontext()


def pause_before_review(inp, out, clock, plan=None):
    """Ask before the Anki review starts; p pauses first. Returns the seconds paused (0 without a pause).
    The review's clock starts after this, so the pause counts nowhere. `plan` goes to the web page."""
    try:
        if inp(with_data(START_REVIEW, {"anki": plan}) if plan else START_REVIEW).strip().lower() != "p":
            return 0
        began = clock()
        out("\n☕ Take your time. The review starts when you're back.")
        inp(PAUSED)
        return clock() - began
    except (EOFError, KeyboardInterrupt):
        return 0


def anki_minutes_left(pacer, session_minutes, override=None):
    if override:
        return override
    left = round(session_minutes - pacer.lesson_minutes())
    return max(ANKI_MIN, min(ANKI_MAX, left))


def run_lesson(day, left, date, text_result, cards, exercises, *, anki, deck_words, mark_done, log_path,
               llm, inp=input, out=print, session_minutes=SESSION_MINUTES, anki_minutes=None,
               offer_limits=True, sync=True, complete=True, pause=True, clock=time.time,
               lesson_words=None, make_card=None, max_reviews=None, warmup=None, screen=None, material=None,
               warmup_items=None, place=None, restarted=False, grammar_notes=None, tutor=None):
    """Run the whole guided lesson. Returns the run record, with timing. `screen` is the full-screen app.
    With `material` (a Generation) each part is fetched when its section begins, waiting for it if it is
    still being written; `warmup_items` is then how many warm-up items to plan for.
    `place` says how far an earlier run of this lesson got: what was passed is not asked again."""
    pacer = Pacer(inp, out, clock, pause, screen)
    inp = pacer.inp = pacer.timed(inp)  # breaks are not study time
    place = Place(date) if place is None else place
    pacer.earlier = place.minutes * 60
    run = {**new_run(), "sections": [s.id for s in day.sections], "lesson_date": place.lesson_date, "passed": []}
    if tutor:  # it knows the lesson, and its questions and answers are saved with the run
        tutor.day, tutor.run, run["tutor"] = day, run, tutor.record
    if getattr(screen, "slips", None) is not None:  # dictation slips fixed on the web page, logged as they come
        run["slips"] = screen.slips
    if restarted:
        run["restarted"] = True
    earlier = [r for r in place.records if r["how"] != "flagged"]

    def save_step(step):
        run["passed"].append(step)
        log_run(log_path, date, run)
    place.save = save_step
    material = material or {}

    def fetch(key, value, show=None):
        """This section's material: the value given, or what was written in the background."""
        if key not in material:
            return value
        running = pacer._open[0] if pacer._open else None
        pacer.stop()  # waiting is not study time
        pacer.show(show or key)
        try:
            return wait_for(key, value)
        finally:
            if running == key:  # a section that fetches its material once begun (grammar) goes on being timed
                pacer.start(running)

    def wait_for(key, value):
        while True:
            job = material.jobs[key]
            if not job.finished.is_set():
                began = time.time()
                if screen:
                    screen.loading(job)
                found = material.wait(key, lambda: bool(screen and screen.stopping))
                if screen:
                    screen.loading(None)
                run["waited_seconds"] = round(run.get("waited_seconds", 0) + time.time() - began, 1)
                if not found:
                    screen.stopping = False
                    raise Quit
            if not job.problems or job.accepted:
                return job.result
            for problem in job.problems:
                out(f"   ⚠️ {problem}")
            reply = inp(Prompt(f"\n   ⏎ Press Enter to try again, or s to go on without ({job.title}) ",
                               f"{job.title}: some parts are missing. Try again?",
                               [("Enter", "try again"), ("s", "go on without"), STOP])).strip().lower()
            if reply == ":q":
                raise Quit
            if reply == "s":
                job.accepted = True
                return job.result
            if not screen:
                out("   ⏳ Trying again ...")
            material.retry(key)

    lookup = Lookup(anki, llm, lesson_words, [w["word"] for w in day.new_words], date, run, inp, out,
                    make_card=make_card, default_section=day.sections[0].id)
    pacer.lookup = lookup
    if hasattr(screen, "use_lookup"):  # the web page looks up selected text, and ticks the words to make cards of
        screen.use_lookup(lookup)

    def ask(batch):
        batch = with_bags(batch, lesson_words, [w["word"] for w in day.new_words + day.known_words])
        return ask_items(batch, run, log_path, date, pacer.untimed(llm), inp, out, lookup)

    steps = {"reading": [f"reading:{s.id}" for s in day.sections], "words": [f"words:{w['word']}" for w in day.new_words],
             "grammar": ["grammar"]}
    done = [key for key, needed in steps.items() if needed and all(place.has(step) for step in needed)]
    time_left = round(session_minutes - place.minutes)  # what an earlier run today used is gone
    plan = plan_minutes(time_left, len((warmup or {}).get("items", [])) if warmup_items is None else warmup_items, done)
    if screen:
        screen.plan(plan, time_left)
    finished = True
    try:
        intro(day, left, date, plan, time_left, pacer, out, place)
        warm_up(fetch("warmup", warmup), ask, pacer, out, place)
        text_result = fetch("reading", text_result)
        if tutor:
            tutor.texts = text_result
        items = (exercises or {}).get("items", []) if "practice" not in material else text_items(text_result)
        reading(text_result, items, ask, pacer, out, place, bool(screen))
        cards, complete = fetch("words", (cards, complete)) or ({}, False)
        if tutor:
            tutor.cards = cards
        word_cards(day, cards, pacer, out, place, bool(screen))
        grammar(day, pacer, out, place, bool(screen), lambda: fetch("grammar", grammar_notes) or {},
                {w: info.get("pinyin") for w, info in (lesson_words or {}).items() if info.get("pinyin")})
        if "practice" in material:  # the cloze comes with the text, the rest was written apart
            written = (fetch("practice", None) or {}).get("items", [])
            items = [i for i in items if i["kind"] == "cloze"] + [i for i in written if i["kind"] not in ("mcq", "cloze")]
        every = [i for i in items if i["kind"] != "mcq"]
        practice = place.left(every)
        if practice:
            pacer.start("practice")
            header(out, "✏️", "Practice", f"{len(practice)} items" + (f" · {len(every) - len(practice)} done earlier" if len(practice) < len(every) else ""), "Enter skips · ! flags a bad item · ?word looks a word up · ? alone shows the pinyin of blanks · :q stops")
            if not ask(practice):
                raise Quit
    except (Quit, KeyboardInterrupt, EOFError):
        finished = False
        out("\n⏹️ Lesson stopped.")
    pacer.stop()
    pacer.show("finish")
    results_last = getattr(screen, "results_last", False)  # the web page: the Anki review, then the results

    def results():
        summarize(run, out)
        if earlier:
            whole = earlier + [i for i in run["items"] if i["how"] != "flagged" and not i.get("warmup")]
            out(f"🎯 Whole lesson, with the earlier part: {sum(i['correct'] for i in whole)}/{len(whole)} correct")
    finish_run(run, log_path, date, finished, out, summary=False)
    if not results_last:
        results()

    unwritten = "words" in material and not material.jobs["words"].finished.is_set()
    if "words" in material and not unwritten:
        cards, complete = material.jobs["words"].result or ({}, False)
    add = complete or unwritten
    if add and not finished:
        try:
            add = not pacer.asleep and inp(Prompt("\nYou stopped early. Add the cards to Anki and mark the day done anyway? [y/N] ",
                             "You stopped early. Add the cards to Anki and mark the day done anyway?",
                             YES_NO)).strip().lower() in ("y", "yes")
        except EOFError:
            add = False
        if add and unwritten:
            try:
                cards, complete = fetch("words", None, show="finish") or ({}, False)
            except (Quit, KeyboardInterrupt):
                add = complete = False
    if not complete and (add or finished or not unwritten):
        add = False
        out("\n⚠️ Not adding anything to Anki: today's cards are incomplete (failed cards or --limit). "
            "Rerun without --limit, or rerun to retry. The day is not marked done.")
    lookups_done = False
    if add:
        minutes = anki_minutes_left(pacer, session_minutes - place.minutes, anki_minutes)
        if results_last:  # the web page: adding the cards and the plan are the Anki step
            pacer.show("anki")
        ok, n_new, older = add_cards(day, cards, date, anki, deck_words() if callable(deck_words) else deck_words,
                                    mark_done, out)
        if ok:
            n_new += lookup.add_cards(deck_words)
            lookups_done = True
            with drawn(screen, "plan"):
                out(f"\n⏱️ The lesson took {pacer.lesson_minutes() + place.minutes:.0f} min, so today's Anki review gets {minutes} min.")
                info = plan_anki(n_new, anki, minutes, older, offer_limits, inp, out, max_reviews=max_reviews)
            if sync:
                with drawn(screen, "plan"):  # the page says "Synced" on its plan
                    sync_anki(anki, out)
            else:
                out("\n⚠️ Sync skipped (--no-sync). Sync before you review on your phone.")
            pacer.show("anki")
            with drawn(screen, "plan"):
                header(out, "⏰", "Anki review")
                out("Time to start the day's Anki review!")
                out(f"   ⏲️ Set a timer for {minutes} minutes.")
                out(f"   About {info['reviews']} reviews + {n_new} new cards"
                    + (f" ({info['carried']} reviews carry over to tomorrow)." if info["carried"] else "."))
            plan_data = {"minutes": minutes, "session": session_minutes, "reviews": info["reviews"], "new": n_new,
                         "carried": info["carried"], "synced": bool(sync), "learned": round(pacer.learned())}
            paused = pause_before_review(inp, out, pacer.clock, plan_data)
            pacer.start("anki")
            try:
                while True:
                    done = inp(with_data(REVIEWING, {"review": {"minutes": minutes, "paused": False}}))
                    if done.strip().lower() != "p":
                        break
                    pacer.stop()  # a pause in the review isn't timed
                    began = pacer.clock()
                    inp(with_data(REVIEW_PAUSED, {"review": {"minutes": minutes, "paused": True}}))
                    paused += pacer.clock() - began
                    pacer.start("anki")
            except (EOFError, KeyboardInterrupt):
                done = ""
            if paused:
                run["paused_seconds"] = round(paused, 1)
            pacer.stop()
            if done.strip().lower() == "b":
                pacer.ignore("anki")
            run["anki_minutes_planned"] = minutes
    pacer.show("finish")
    if results_last:
        with drawn(screen, "results"):
            results()
    if not lookups_done:
        lookup.add_cards(deck_words)
    lookup.summary(out)
    with drawn(screen, "results"):
        timing_table(pacer, plan, out)
    pacer.end_break(tell=False)   # stopped while paused: that pause is a break too
    run["timing"] = {"seconds": {k: round(v, 1) for k, v in pacer.seconds.items()}, "plan_minutes": plan,
                     "session_minutes": session_minutes, "away_seconds": {k: round(v, 1) for k, v in pacer.away.items()},
                     "ignored": list(pacer.ignored)}
    log_run(log_path, date, run)
    return run
