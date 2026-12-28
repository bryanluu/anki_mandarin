"""Look up words you do not know while answering questions (step 5f).

At any question, type a word instead of an answer: Chinese by itself works at a multiple-choice
question, and ?word (or ?a pasted sentence) works at every question, since Chinese is a real answer
for translate, rearrange and fix. You see the pinyin and meaning, then the same question is asked again.

A word that is already in your deck is tagged "lookup" and made due today. A word that is not
is only listed: at the end of the lesson you choose which ones get a card, so Anki is not filled
with proper nouns and one-offs. Everything is logged in the run.
"""
import re
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils.ollama_client import generate_json  # noqa: E402
from utils.pos_labels import LABELS  # noqa: E402
import names  # noqa: E402
from prompts import Prompt  # noqa: E402
from anki_inject import DECK, MODEL, card_html, card_tags, norm, space_pinyin  # noqa: E402

CJK = re.compile(r"[\u4e00-\u9fff]")
SEPARATORS = re.compile(r"[\s,，、;；]+")
MAX_WORD = 4      # longer pieces are treated as phrases
MAX_WORDS = 6     # words per lookup
TAG = "lookup"


# ----------------------------------------------------------------------- input

def lookup_query(response, item):
    """The text to look up if this answer is a lookup, else None. "?x" works everywhere (also with
    a full-width ？); at a multiple-choice question or a pause any Chinese is a lookup, since no Chinese
    answer is expected there."""
    r = response.strip()
    if r[:1] in ("?", "？"):
        return r[1:].strip()
    if item["kind"] in ("mcq", "pause") and CJK.search(r):
        return r
    return None


def split_query(text):
    """("words", [..]) when the text is one or more short words (spaces, commas and punctuation are
    ignored, so a copied "将来，教师。" works), else ("phrase", text) for a sentence."""
    pieces = ["".join(CJK.findall(p)) for p in SEPARATORS.split(text) if CJK.search(p)]
    if pieces and all(len(p) <= MAX_WORD for p in pieces):
        return "words", list(dict.fromkeys(pieces))[:MAX_WORDS]
    return "phrase", text.strip()


# ------------------------------------------------------------------------ Qwen

def identify_prompt(text, feedback=None):
    kinds = ", ".join(LABELS)
    prompt = f"""You help a Mandarin learner at HSK 4 level who did not understand this Chinese text: {text}
If it is ONE word (or a set expression of up to four characters), reply with ONLY this JSON object:
{{"is_word": true, "word": "...", "pinyin": "tone marks, one space between syllables", "pos": ["noun"], "gloss": "plain English, at most 6 words", "example": {{"zh": "a short natural sentence with the word", "en": "..."}}}}
If it is a longer phrase or a sentence, reply with ONLY this JSON object:
{{"is_word": false, "translation": "natural English", "words": [{{"word": "...", "pinyin": "...", "gloss": "..."}}]}}
Rules: pos uses only these names: {kinds}. In a phrase, list the words that carry meaning in order (at most 10), skipping names and punctuation."""
    if feedback:
        prompt += "\n\nYour previous reply had these problems, fix them:\n- " + "\n- ".join(feedback)
    return prompt


def check_identified(data, text):
    """(clean result, problems). A word result needs word/pinyin/pos/gloss; a phrase needs words."""
    if not isinstance(data, dict):
        return None, ["reply is not a JSON object"]
    if data.get("is_word") is False:
        words = [w for w in (data.get("words") or []) if isinstance(w, dict) and CJK.search(str(w.get("word", "")))]
        if not words or not str(data.get("translation", "")).strip():
            return None, ["a phrase needs a translation and a list of words"]
        return {"kind": "phrase", "translation": str(data["translation"]).strip(),
                "words": [{"word": "".join(CJK.findall(str(w["word"]))), "pinyin": " ".join(str(w.get("pinyin", "")).split()),
                           "gloss": str(w.get("gloss", "")).strip()} for w in words[:10]]}, []
    problems = []
    word = "".join(CJK.findall(str(data.get("word", ""))))
    if word != "".join(CJK.findall(text)):
        problems.append(f"word must be exactly {text}")
    pinyin = " ".join(str(data.get("pinyin", "")).split())
    if not pinyin or CJK.search(pinyin):
        problems.append("pinyin must be written in tone-marked pinyin")
    pos = data.get("pos")
    pos = [pos] if isinstance(pos, str) else pos
    if not isinstance(pos, list) or not pos or not set(pos) <= set(LABELS):
        problems.append("pos must be a list of these names: " + ", ".join(LABELS))
    gloss = str(data.get("gloss", "")).strip()
    if not gloss or len(gloss) > 60:
        problems.append("gloss must be short plain English")
    if problems:
        return None, problems
    example = data.get("example")
    if not (isinstance(example, dict) and word in str(example.get("zh", "")) and str(example.get("en", "")).strip()):
        example = None
    return {"kind": "word", "word": word, "pinyin": pinyin, "pos": list(dict.fromkeys(pos)), "gloss": gloss,
            "example": example}, []


def back_field(html_text, attr):
    m = re.search(rf'data-{attr}="([^"]*)"', html_text)
    return m.group(1) if m else ""


# ---------------------------------------------------------------------- lookup

class Lookup:
    """Callable used by the exercise loop: lookup(query, item). Keeps the words flagged this lesson."""

    def __init__(self, anki, llm=generate_json, lesson_words=None, today_words=(), date="", run=None,
                 inp=input, out=print, make_card=None, default_section=None):
        self.anki, self.llm, self.date, self.inp, self.out = anki, llm, date, inp, out
        self.lesson_words = lesson_words or {}
        self.today = {norm(w) for w in today_words}
        self.run = run if run is not None else {}
        self.make_card, self.default_section = make_card, default_section
        self.flags = {}  # norm(word) -> entry
        self.last = None  # the last look-up as values (lookup_result), for the web page
        self.shown = None  # called with each typed look-up's result (the web page shows it as a card)
        self.ticks = False  # the web page's "Make a card" ticks choose the cards, not a question at the end
        self.lock = threading.RLock()  # the page looks up from another thread than the lesson
        self.quiet = threading.local()  # set while the page looks up: nothing is printed

    # -- entry points
    def __call__(self, query, item):
        section = item.get("section") or self.default_section
        if not CJK.search(query):
            self.say("   🔎 Type a Chinese word after ?, for example ?将来 (a pasted sentence works too).")
            return
        with self.lock:
            self.last = None
            mode, value = split_query(query)
            if mode == "words":
                for word in value:
                    self.one_word(word, section, query)
            else:
                self.phrase(value, section)
            if self.shown and self.last:
                self.shown(query, self.last)

    def ask(self, text, section=None):
        """A look-up from text selected on the web page: the result as values (see `result`), nothing printed.
        A word in the deck is still tagged and made due, and a new one is kept for the end of the lesson."""
        if not CJK.search(text):
            return {"kind": "none", "text": text, "note": "Select some Chinese to look it up."}
        with self.lock:
            self.quiet.on = True
            try:
                self.last = None
                mode, value = split_query(text)
                if mode == "words" and len(value) == 1:
                    self.one_word(value[0], section or self.default_section, text)
                else:
                    self.phrase(text if mode == "words" else value, section or self.default_section)
                return self.last or {"kind": "none", "text": text, "note": "Qwen could not look it up just now."}
            finally:
                self.quiet.on = False

    def keep(self, word, yes):
        """The page's "Make a card" tick for a looked-up word not in the deck."""
        with self.lock:
            entry = self.flags.get(norm(word))
            if entry and entry["status"] == "new":
                entry["keep"] = bool(yes)
                return True
            return False

    def say(self, *lines):
        if not getattr(self.quiet, "on", False):
            self.out(*lines)

    def result(self, word, status, pinyin, meaning, example=None, deck=None, note=""):
        """A word's look-up as values: status deck (with `deck`: review, learning, suspended, unknown), today
        (one of today's new words) or new (with `keep`, the "Make a card" tick)."""
        entry = self.flags.get(norm(word)) or {}
        self.last = {"kind": "word", "word": word, "pinyin": pinyin, "meaning": meaning, "status": status,
                     "deck": deck, "example": example, "keep": bool(entry.get("keep")) if status == "new" else None, "note": note}

    # -- Anki helpers (every call is guarded: a failing Anki must not end the lesson)
    def _anki(self, action, **params):
        try:
            return self.anki(action, **params), True
        except (Exception, SystemExit):
            return None, False

    def deck_note(self, word):
        """The deck's note for the word, None if it is not there, False if Anki could not be asked."""
        ids, ok = self._anki("findNotes", query=f'deck:"{DECK}" "Chinese:{word}"')
        if not ok:
            return False
        if not ids:
            return None
        info, ok = self._anki("notesInfo", notes=ids[:1])
        if not ok or not info:
            return False
        back = info[0]["fields"].get("Back", {}).get("value", "")
        return {"id": ids[0], "pinyin": back_field(back, "pinyin"), "meaning": back_field(back, "meaning"),
                "pos": back_field(back, "pos").replace(";", ", ")}

    def mark_for_review(self, word):
        """Tag the card "lookup" and make it due today if it is a review card.
        Returns "review", "learning" (new or in learning, it comes up anyway) or "suspended"."""
        cards, ok = self._anki("findCards", query=f'deck:"{DECK}" "Chinese:{word}"')
        infos, ok2 = self._anki("cardsInfo", cards=cards) if ok and cards else ([], False)
        if not ok2 or not infos:
            return "unknown"
        self._anki("addTags", notes=sorted({c["note"] for c in infos}), tags=TAG)
        if all(c.get("queue") == -1 for c in infos):
            return "suspended"
        due = [c["cardId"] for c in infos if c.get("type") == 2 and c.get("queue") in (2, 3)]
        if due:
            _, ok3 = self._anki("setDueDate", cards=due, days="0")
            return "review" if ok3 else "unknown"
        return "learning"

    # -- Qwen
    def identify(self, text, section):
        feedback = None
        for _ in range(2):
            try:
                data = self.llm(identify_prompt(text, feedback))
            except ValueError as e:
                feedback = [str(e)]
                continue
            result, feedback = check_identified(data, text)
            if result:
                return result
        self.say(f"   ⚠️ Qwen could not look up {text} ({'; '.join(feedback or [])}).")
        return None

    # -- one word
    def one_word(self, word, section, query=None):
        key = norm(word)
        if key in self.flags:
            e = self.flags[key]
            self.say(f"\n   🔎 {word}   {e['pinyin']}\n      {e['gloss']}\n      (already looked up in this lesson)")
            self.result(word, e["status"] if e["status"] in ("deck", "today") else "new", e["pinyin"], e["gloss"],
                        deck=e.get("deck"))
            return
        note = self.deck_note(word)
        if note:
            status = self.mark_for_review(word)
            self.say(f"\n   🔎 {word}   {note['pinyin']}")
            self.say(f"      {note['pos']}: {note['meaning']}" if note["pos"] else f"      {note['meaning']}")
            self.say({"review": "      📚 In your deck. Tagged 'lookup' and set to review today.",
                      "learning": "      📚 In your deck. Tagged 'lookup'; it is new or in learning, so it comes up anyway.",
                      "suspended": "      📚 In your deck but suspended. Tagged 'lookup', nothing else changed.",
                      "unknown": "      📚 In your deck, but Anki could not be updated just now."}[status])
            self.record(word, "deck", note["pinyin"], note["meaning"], section, query)
            self.flags[key]["deck"] = status
            self.result(word, "deck", note["pinyin"], f"{note['pos']}: {note['meaning']}" if note["pos"] else note["meaning"],
                        deck=status)
            return
        if key in self.today and word in self.lesson_words:
            info = self.lesson_words[word]
            self.say(f"\n   🔎 {word}   {info['pinyin']}\n      {info.get('english', '')}")
            self.say("      🆕 One of today's new words: you will meet its card in a moment.")
            self.record(word, "today", info["pinyin"], info.get("english", ""), section, query)
            self.result(word, "today", info["pinyin"], info.get("english", ""))
            return
        info = self.lesson_words.get(word)
        example = None
        entry = None
        if info:
            entry = {"word": word, "pinyin": info["pinyin"], "pos": list(info["pos"]), "gloss": info.get("english", ""),
                     "section": info.get("section"), "lesson": True}
        if not entry or not entry["pos"]:
            found = self.identify(word, section)
            if not found:
                return
            if found["kind"] == "phrase":
                self.show_phrase(found, section, word)
                return
            example = found["example"]
            entry = {"word": word, "pinyin": entry["pinyin"] if entry else found["pinyin"], "pos": found["pos"],
                     "gloss": (entry or {}).get("gloss") or found["gloss"],
                     "section": (entry or {}).get("section"), "lesson": bool(entry)}
        entry["section"] = entry.get("section") or section
        self.say(f"\n   🔎 {word}   {entry['pinyin']}")
        self.say(f"      {', '.join(LABELS[p] for p in entry['pos'])}: {entry['gloss']}")
        if example:
            self.say(f"      • {example['zh']} ({example['en']})")
        if note is False:
            self.say("      ⚠️ Could not check your deck. It is added at the end if it is not there.")
        self.say("      ➕ Not in your deck. Tick \"Make a card\" to add it at the end of the lesson." if self.ticks
                 else "      ➕ Not in your deck. At the end of the lesson you can choose whether to add it.")
        self.flags[key] = {**entry, "status": "new"}
        self.record(word, "new", entry["pinyin"], entry["gloss"], entry["section"], query)
        self.result(word, "new", entry["pinyin"], f"{', '.join(LABELS[p] for p in entry['pos'])}: {entry['gloss']}", example,
                    note="Couldn't check your deck just now." if note is False else "")

    # -- a phrase or sentence
    def phrase(self, text, section):
        found = self.identify(text, section)
        if found and found["kind"] == "phrase":
            self.show_phrase(found, section, text)
        elif found:
            self.one_word("".join(CJK.findall(text)), section, text)

    def show_phrase(self, found, section, text=""):
        """The translation and the words, then back to the question. Nothing is kept: to keep one of the
        words (and choose at the end whether it gets a card), look it up on its own."""
        self.last = {"kind": "phrase", "text": text, "translation": found["translation"],
                     "words": [{"word": w["word"], "pinyin": w["pinyin"], "gloss": w["gloss"],
                                "today": norm(w["word"]) in self.today} for w in found["words"]]}
        self.say(f"\n   🔎 {text}\n      {found['translation']}")
        for w in found["words"]:
            soon = "  (one of today's new words: its card comes in a moment)" if norm(w["word"]) in self.today else ""
            self.say(f"      • {w['word']}  {w['pinyin']}  {w['gloss']}{soon}")
        if found["words"]:
            self.say("      💡 To keep one of these words, look it up on its own.")

    def record(self, word, status, pinyin, gloss, section, query):
        names.add(word, pinyin)
        self.run.setdefault("lookups", []).append({"word": word, "status": status, "pinyin": pinyin, "gloss": gloss,
                                                   "section": section, "query": query})
        if status != "new":
            self.flags[norm(word)] = {"word": word, "pinyin": pinyin, "gloss": gloss, "status": status}

    # -- end of the lesson
    def pending(self):
        return [e for e in self.flags.values() if e["status"] == "new"]

    def build_note(self, entry, card):
        py, warn = space_pinyin(card["word"], card["pinyin"])
        tags = card_tags(card, entry.get("section") or self.default_section or "lookup", self.date)
        tags = list(dict.fromkeys([TAG, *tags]))
        return {"deckName": DECK, "modelName": MODEL, "fields": {"Chinese": card["word"], "Back": card_html(card, py)},
                "tags": tags, "options": {"allowDuplicate": False}}, warn

    def add_cards(self, deck_words, out=None):
        """Build and add a card for every new looked-up word. Returns the number added. Failures are
        reported, never raised."""
        out = out or self.out
        todo = self.pending()
        if not todo:
            return 0
        try:
            have = {norm(w) for w in (deck_words() if callable(deck_words) else deck_words)}
        except (Exception, SystemExit):
            have = set()
        for entry in list(todo):
            if norm(entry["word"]) in have:
                out(f"  {entry['word']} is already in your deck, nothing to add.")
                entry["status"] = "deck"
                todo.remove(entry)
        if not todo:
            return 0
        chosen = [e for e in todo if e.get("keep")] if self.ticks else self.choose(todo, out)
        for entry in todo:
            if entry not in chosen:
                entry["status"] = "skipped"
        if not chosen:
            self.sync_log()
            return 0
        out(f"\n🔎 Adding {len(chosen)} looked-up word(s) to Anki")
        make_card = self.make_card
        if make_card is None:
            from ai_lesson import generate_card as make_card  # noqa: PLC0415 (lazy: avoids an import cycle)
        added = 0
        for entry in chosen:
            word = entry["word"]
            try:
                card = make_card({"word": word, "pinyin": entry["pinyin"], "pos": entry["pos"],
                                  "english": entry["gloss"]})
                note, warn = self.build_note(entry, card)
            except Exception as e:  # CardError, bad pinyin, Qwen down
                out(f"  ⚠️ no card for {word}: {e}")
                continue
            nid, ok = self._anki("addNote", note=note)
            if not ok or nid is None:
                out(f"  ⚠️ could not add {word} to Anki")
                continue
            back, ok = self._anki("notesInfo", notes=[nid])
            if not ok or not back or back[0]["fields"]["Back"]["value"] != note["fields"]["Back"]:
                out(f"  ⚠️ {word} was added but did not read back the same; check it in Anki")
            if warn:
                out(f"  ⚠️ {warn}")
            out(f"  added: {word}  [{', '.join(note['tags'])}]")
            entry["status"] = "added"
            have.add(norm(word))
            added += 1
        self.sync_log()
        return added

    def choose(self, todo, out):
        """List the words that are not in the deck and ask which to add. Enter adds none."""
        out("\n🔎 Words you looked up that are not in your deck:")
        for n, e in enumerate(todo, 1):
            out(f"   {n}. {e['word']}  {e['pinyin']}  {e['gloss']}")
        try:
            answer = self.inp(Prompt("   Add which to Anki? Numbers (e.g. 1 3), all, or Enter for none\n   ▶ ", "Add which to Anki?",
                                     [("1 3", "pick by number"), ("all", "add all"), ("Enter", "none")])).strip().lower()
        except (EOFError, KeyboardInterrupt):
            return []
        if answer in ("all", "a", "y", "yes"):
            return list(todo)
        return [todo[int(n) - 1] for n in dict.fromkeys(re.findall(r"\d+", answer)) if 1 <= int(n) <= len(todo)]

    def sync_log(self):
        """Copy each word's final status into the run log."""
        for item in self.run.get("lookups", []):
            e = self.flags.get(norm(item["word"]))
            if e and item["status"] == "new" and e["status"] in ("added", "deck", "skipped"):
                item["status"] = e["status"]

    def summary(self, out=None):
        out = out or self.out
        found = self.run.get("lookups", [])
        if not found:
            return
        counts = {}
        for item in found:
            counts[item["status"]] = counts.get(item["status"], 0) + 1
        parts = [f"{counts[k]} {label}" for k, label in (("added", "added to Anki"), ("skipped", "not added"), ("new", "not added"),
                                                          ("deck", "in your deck, due today"),
                                                          ("today", "today's new words")) if k in counts]
        out(f"\n🔎 Looked up {len(found)} word(s): " + ", ".join(parts))
