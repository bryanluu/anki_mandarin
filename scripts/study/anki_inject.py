"""Put the lesson's new cards into Anki and size the day's review (step 5 of 6).

All functions take `anki`, a callable anki(action, **params) -> result, so they can be tested
without Anki. Nothing here is called in a dry run except the read-only budget estimate.
"""
import html
import re
import statistics
import time
import unicodedata

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils.hsk_level import level_tag  # noqa: E402
from utils.pos_labels import LABELS  # noqa: E402
from prompts import YES_NO, Prompt  # noqa: E402

DECK = "Keats Mandarin"
MODEL = "Mandarin Vocabulary"
DEFAULT_REVIEW_S, DEFAULT_LEARN_S, VIEWS_PER_NEW = 8.0, 12.0, 3
MIN_SAMPLES = 20


def norm(text):
    return "".join(unicodedata.normalize("NFKC", text).split())


# --------------------------------------------------------------------- pinyin

SYLLABLE = re.compile(r"^(?:zh|ch|sh|[bpmfdtnlgkhjqxzcsrwy])?[aeiouü]+(?:ng|n)?r?$")
VOWELS = "aeiouü"


def _base(ch):
    return unicodedata.normalize("NFD", ch)[0].lower()


def _split_syllables(joined, count):
    """Split unspaced pinyin into exactly `count` syllables, or None. A syllable ending in n, ng
    or r is not allowed to run straight into a vowel (pinyin writes an apostrophe there), which
    is what makes kěnéng come out as kě néng."""
    base = "".join(_base(c) for c in joined)

    def walk(i, left):
        if left == 0:
            return [] if i == len(joined) else None
        for j in range(min(len(joined), i + 6), i, -1):
            if not SYLLABLE.match(base[i:j]):
                continue
            if base[j - 1] in "nrg" and j < len(joined) and base[j] in VOWELS:
                continue
            rest = walk(j, left - 1)
            if rest is not None:
                return [joined[i:j]] + rest
        return None
    return walk(0, count)


def _split_chunks(chunks, count):
    if not chunks:
        return [] if count == 0 else None
    for k in range(1, min(count, 6) + 1):
        first = _split_syllables(chunks[0], k)
        rest = _split_chunks(chunks[1:], count - k) if first else None
        if first and rest is not None:
            return first + rest
    return None


def _has_tone(syllable):
    return any(c in "\u0300\u0301\u0304\u030c" for c in unicodedata.normalize("NFD", syllable))


def _is_syllable(part):
    return bool(SYLLABLE.match("".join(_base(c) for c in part)))


def space_pinyin(word, pinyin):
    """Pinyin with one space between syllables, like the rest of the deck. Returns (text, warning).
    Spaced pinyin with the right syllable count is kept; otherwise it is split again in code."""
    text = unicodedata.normalize("NFC", pinyin).replace("ɡ", "g").strip()
    chars = [c for c in word if "\u4e00" <= c <= "\u9fff"]
    if len(chars) != len(word.replace(" ", "")) or len(chars) < 2:
        return " ".join(text.split()), None
    counts = [len(chars)] + ([len(chars) - 1] if "儿" in chars else [])
    parts = text.replace("'", " ").replace("’", " ").split()
    if len(parts) == counts[0] and all(_is_syllable(p) for p in parts):
        return " ".join(parts), None
    chunks = ["".join(c.split()) for c in re.split(r"['’]", text) if c.strip()]  # an apostrophe is a hard boundary
    options = [o for o in (_split_chunks(chunks, n) for n in counts) if o]
    if options:  # for words ending in 儿 prefer the split in which every syllable carries a tone mark
        return " ".join(min(options, key=lambda o: sum(not _has_tone(x) for x in o))), None
    return " ".join(text.split()), f"could not syllable-split the pinyin of {word}: {pinyin}"


# ------------------------------------------------------------------- note HTML

def _t(text):
    return html.escape(text, quote=False)


def _a(text):
    return html.escape(text, quote=True)


def _section(label, content):
    pretty = {"structure": "Structure", "examples": "Examples", "note": "Note"}[label]
    return (f'<div class="section {label}" style="text-align:left; font-size:18px; margin-bottom:8px; ">'
            f'<b>{pretty}:</b><br>{content}</div>')


def card_html(card, pinyin):
    labels = [LABELS[p] for p in card["pos"]]
    meaning = "; ".join(m["gloss"] for m in card["meanings"])
    shown = "; ".join(f"{LABELS[m['pos']]}: {m['gloss']}" for m in card["meanings"])
    sections = []
    if card.get("structure"):
        sections.append(_section("structure", _t(card["structure"])))
    sections.append(_section("examples", "<br>".join(f"• {_t(e['zh'])} ({_t(e['en'])})" for e in card["examples"])))
    if card.get("note"):
        sections.append(_section("note", _t(card["note"])))
    return (f'<div class="card-single" data-word="{_a(card["word"])}" data-pinyin="{_a(pinyin)}" '
            f'data-meaning="{_a(meaning)}" data-pos="{";".join(labels)}">'
            '<div class="card-header" style="text-align:center; font-size:24px; margin-bottom:10px;">'
            f'<span class="pinyin"><b>{_t(pinyin)}</b></span> <span class="meaning">[{_t(shown)}]</span></div>'
            '<hr><div class="card-body" style="text-align:left; font-size:18px;">'
            + "".join(sections) + "</div></div>")


def card_tags(card, section_id, date):
    level = level_tag(card["word"])  # official HSK 3.0 level, if the word is on the list
    tags = [*([level] if level else []), *card["pos"], *card.get("context", []), section_id, f"lesson-{date}"]
    return list(dict.fromkeys(tags))


def section_of(day, word):
    key = norm(word)
    for sec in day.sections:
        if any(norm(w["word"]) == key for w in sec.words):
            return sec.id
    return day.sections[0].id


def build_notes(day, cards, date):
    """[(note dict for AnkiConnect, warning or None)] for each new word that has a card."""
    notes = []
    for w in day.new_words:
        card = cards.get(w["word"])
        if not card:
            continue
        py, warn = space_pinyin(card["word"], card["pinyin"])
        notes.append(({"deckName": DECK, "modelName": MODEL,
                       "fields": {"Chinese": card["word"], "Back": card_html(card, py)},
                       "tags": card_tags(card, section_of(day, w["word"]), date),
                       "options": {"allowDuplicate": False}}, warn))
    return notes


# ------------------------------------------------------------------- injecting

def inject(day, cards, date, anki, deck_words, out=print):
    """Add the new cards. Words already in the deck are skipped, nothing is overwritten. Returns
    {"added": [(word, note id)], "skipped": [...], "warnings": [...]}."""
    have = {norm(w) for w in deck_words}
    added, skipped, warnings = [], [], []
    for note, warn in build_notes(day, cards, date):
        word = note["fields"]["Chinese"]
        if warn:
            warnings.append(warn)
        if norm(word) in have:
            skipped.append(word)
            out(f"  skipped (already in the deck): {word}")
            continue
        nid = anki("addNote", note=note)
        added.append((word, nid))
        have.add(norm(word))
        out(f"  added: {word}")
    return {"added": added, "skipped": skipped, "warnings": warnings}


def verify(day, cards, date, anki, added):
    """Read the added notes back and compare them with what was meant to be written."""
    problems = []
    if not added:
        return problems
    ids = [nid for _, nid in added]
    found = anki("findNotes", query=f'deck:"{DECK}" nid:{",".join(str(i) for i in ids)}')
    if len(found) != len(ids):
        problems.append(f"expected {len(ids)} new notes in the deck, found {len(found)}")
    expected = {n["fields"]["Chinese"]: n for n, _ in build_notes(day, cards, date)}
    for info in anki("notesInfo", notes=ids):
        word = info["fields"]["Chinese"]["value"]
        want = expected.get(word)
        if not want:
            problems.append(f"{word}: not one of today's cards")
            continue
        back = info["fields"]["Back"]["value"]
        if back != want["fields"]["Back"]:
            problems.append(f"{word}: card HTML differs from what was written")
        if {t.lower() for t in info["tags"]} != {t.lower() for t in want["tags"]}:
            problems.append(f"{word}: tags {sorted(info['tags'])} != {sorted(want['tags'])}")
        pos = {x for p in re.findall(r'data-pos="([^"]*)"', back) for x in p.split(";") if x}
        head = set(re.findall(r'(?:^|; )(\w+): ', "; ".join(re.findall(r'<span class="meaning">\[(.*?)\]</span>', back))))
        tag_labels = {LABELS[t.lower()] for t in info["tags"] if t.lower() in LABELS}
        if not (pos == head == tag_labels):
            problems.append(f"{word}: header {sorted(head)}, data-pos {sorted(pos)} and tags {sorted(tag_labels)} disagree")
    return problems


# --------------------------------------------------------------------- budget

def review_seconds(anki, days=14, now=None):
    """(seconds per review, seconds per learning view, number of reviews used) from the last days."""
    start = int(((now or time.time()) - days * 86400) * 1000)
    rows = anki("cardReviews", deck=DECK, startID=start) or []
    rev = [r[7] / 1000 for r in rows if r[8] in (1, 2) and r[7] > 0]
    learn = [r[7] / 1000 for r in rows if r[8] == 0 and r[7] > 0]
    cap = lambda xs: [min(x, 60) for x in xs]  # noqa: E731
    r = statistics.median(cap(rev)) if len(rev) >= MIN_SAMPLES else DEFAULT_REVIEW_S
    l = statistics.median(cap(learn)) if len(learn) >= MIN_SAMPLES else DEFAULT_LEARN_S
    return r, l, len(rev) + len(learn)


def deck_stats(anki):
    stats = anki("getDeckStats", decks=[DECK])
    s = next(iter(stats.values()))
    due = len(anki("findCards", query=f'deck:"{DECK}" is:review is:due -is:suspended'))
    unseen = len(anki("findCards", query=f'deck:"{DECK}" is:new -is:suspended'))
    return {"new": s["new_count"], "learn": s["learn_count"], "review": s["review_count"], "due": due, "unseen": unseen}


def minutes(stats, secs):
    r, l, _ = secs
    return (stats["review"] * r + stats["learn"] * l + stats["new"] * l * VIEWS_PER_NEW) / 60


def plan_limits(stats, n_new, secs, budget_min, cfg_new, cfg_rev, older_unseen=0, cap=None):
    """Limits that make the Anki block fit the budget: all of today's new cards (and the older unseen
    ones that queue ahead of them), then as many due reviews as the rest of the time allows. The review
    limit never goes above `cap` if one is given. Returns (new limit, review limit, reviews carried over)."""
    r, l, _ = secs
    new_total = n_new + max(0, older_unseen)
    left = budget_min * 60 - new_total * l * VIEWS_PER_NEW - stats["learn"] * l
    allowed = max(0, int(left // r))
    new_limit = max(cfg_new, new_total)
    review_limit = max(cfg_rev, stats["due"]) if stats["due"] <= allowed else allowed
    if cap is not None:
        review_limit = min(review_limit, cap)
    return new_limit, review_limit, max(0, stats["due"] - review_limit)


def show_budget(stats, n_new, secs, budget_min, limits, out=print, older_unseen=None):
    r, l, n = secs
    basis = f"from {n} reviews in the last 2 weeks" if n >= MIN_SAMPLES else "defaults, not enough review history yet"
    out(f"\n⏱️ Anki time ({budget_min} min budget)")
    out(f"  Speed: {r:.0f}s per review, {l:.0f}s per learning view ({basis})")
    out(f"  Due today: {stats['due']} reviews, {stats['learn']} learning, {n_new} new cards from this lesson")
    new_limit, rev_limit, carried = limits
    shown_new = min(new_limit, n_new + max(0, stats["unseen"] - n_new if older_unseen is None else older_unseen))
    est = (min(stats['due'], rev_limit) * r + stats["learn"] * l + shown_new * l * VIEWS_PER_NEW) / 60
    out(f"  Estimated time with limits {new_limit} new / {rev_limit} reviews a day: about {est:.0f} min")
    if carried:
        out(f"  {carried} reviews would not fit and carry over to tomorrow.")
    older = stats["unseen"] - n_new if older_unseen is None else older_unseen
    if older > 0:
        out(f"  ⚠️ {older} older unseen new card(s) in the deck may queue ahead of today's {n_new}.")
        out(f'     Find them in Anki with: deck:"{DECK}" is:new -tag:lesson-*')


def apply_limits(anki, new_limit, review_limit, ask=input, out=print):
    """Set the deck's daily limits after a y/n prompt. If the options preset is shared with other
    decks, the deck gets its own copy so they are not touched. Returns True if anything changed."""
    cfg = anki("getDeckConfig", deck=DECK)
    cur = (cfg["new"]["perDay"], cfg["rev"]["perDay"])
    if cur == (new_limit, review_limit):
        out("  Daily limits are already right.")
        return False
    sharers = [d for d in anki("deckNames") if d != DECK and anki("getDeckConfig", deck=d)["id"] == cfg["id"]]
    note = f" The preset '{cfg['name']}' is shared with {len(sharers)} other deck(s), so {DECK} gets its own copy." if sharers else ""
    question = f"Set daily limits for {DECK}: new {cur[0]} -> {new_limit}, reviews {cur[1]} -> {review_limit}?{note}"
    limits = {"new": [cur[0], new_limit], "reviews": [cur[1], review_limit], "copy": bool(sharers)}
    answer = ask(Prompt(f"\n{question} [y/N] ", question, YES_NO, data={"limits": limits}))
    if answer.strip().lower() not in ("y", "yes"):
        out("  Limits left as they were.")
        return False
    if sharers:
        new_id = anki("cloneDeckConfigId", name=f"{DECK} (daily lesson)", cloneFrom=cfg["id"])
        if not new_id:
            out("  Could not create a separate preset, limits left as they were.")
            return False
        anki("setDeckConfigId", decks=[DECK], configId=new_id)
        cfg = anki("getDeckConfig", deck=DECK)
    cfg["new"]["perDay"], cfg["rev"]["perDay"] = new_limit, review_limit
    if not anki("saveDeckConfig", config=cfg):
        out("  Anki refused the new limits.")
        return False
    out("  Limits updated.")
    return True


# ------------------------------------------------------------------ the finish

def preview(day, cards, date, anki, deck_words, budget_min, out=print, max_reviews=None):
    """Dry run: what would be added and how long the day's Anki would take. Writes nothing."""
    have = {norm(w) for w in deck_words}
    notes = build_notes(day, cards, date)
    out(f"\n🗂️ Anki (dry run): {len(notes)} cards would be added to {DECK}")
    for note, warn in notes:
        out(f"  {note['fields']['Chinese']}  [{', '.join(note['tags'])}]" + ("  (already in the deck, skipped)" if norm(note["fields"]["Chinese"]) in have else ""))
        if warn:
            out(f"  Warning: {warn}")
    n_new = sum(norm(n["fields"]["Chinese"]) not in have for n, _ in notes)
    stats, secs = deck_stats(anki), review_seconds(anki)
    cfg = anki("getDeckConfig", deck=DECK)
    limits = plan_limits(stats, n_new, secs, budget_min, cfg["new"]["perDay"], cfg["rev"]["perDay"],
                         older_unseen=stats["unseen"], cap=max_reviews or cfg["rev"]["perDay"])
    show_budget(stats, n_new, secs, budget_min, limits, out, older_unseen=stats["unseen"])
    return limits


def add_cards(day, cards, date, anki, deck_words, mark_done, out=print):
    """Add the new cards, read them back, and mark the day done only if they check out.
    Returns (ok, number added, older unseen cards that were already in the deck)."""
    older = deck_stats(anki)["unseen"]
    out(f"\n🗂️ Adding {len(day.new_words)} new cards to Anki")
    result = inject(day, cards, date, anki, deck_words, out)
    problems = verify(day, cards, date, anki, result["added"])
    for w in result["warnings"]:
        out(f"  ⚠️ {w}")
    if problems:
        out("\n❌ Verification failed, the day is NOT marked done:")
        for p in problems:
            out(f"  {p}")
        return False, len(result["added"]), older
    out(f"  ✅ Verified {len(result['added'])} added, {len(result['skipped'])} skipped.")
    mark_done([s.id for s in day.sections])
    out("  ✅ " + day_done_line([s.id for s in day.sections]))
    return True, len(result["added"]), older


def day_done_line(ids):
    """One lesson day can hold two texts: say so, so it doesn't read as two lessons."""
    texts = f"texts {ids[0]} and {ids[1]}" if len(ids) == 2 else ("text " if len(ids) == 1 else "texts ") + ", ".join(ids)
    return f"Lesson day done: {texts}"


def review_limit_warning(due, review_limit, n_new):
    """Lines to print when the due reviews fill the review limit: Anki then shows no new cards unless
    'New cards ignore review limit' is on (Anki's API cannot tell us whether it is). Empty if fine."""
    if due < review_limit:
        return []
    return [f"  ⚠️ {due} reviews are due and the review limit is {review_limit}, so the reviews can use up the whole limit.",
            f"     Then Anki shows 0 of today's {n_new} new cards, unless 'New cards ignore review limit' is on.",
            "     In Anki: deck options, Daily limits, turn on 'New cards ignore review limit' (it applies to all decks)."]


def plan_anki(n_new, anki, budget_min, older_unseen, offer_limits=True, ask=input, out=print, max_reviews=None):
    """Size the Anki review for the time left, and offer to set the daily limits (y/n).
    Returns {"stats", "limits", "estimate"} for the instructions that follow."""
    stats, secs = deck_stats(anki), review_seconds(anki)
    cfg = anki("getDeckConfig", deck=DECK)
    cap = max_reviews or cfg["rev"]["perDay"]  # never raise the review limit past your own setting
    limits = plan_limits(stats, n_new, secs, budget_min, cfg["new"]["perDay"], cfg["rev"]["perDay"],
                         older_unseen=older_unseen, cap=cap)
    show_budget(stats, n_new, secs, budget_min, limits, out, older_unseen=older_unseen)
    if offer_limits and apply_limits(anki, limits[0], limits[1], ask, out):
        after = deck_stats(anki)
        out(f"  Anki now shows {after['new']} new, {after['review']} reviews, {after['learn']} learning today.")
        stats = after
    need = n_new + max(0, older_unseen)
    now = anki("getDeckConfig", deck=DECK)
    now_new, now_rev = now["new"]["perDay"], now["rev"]["perDay"]
    if offer_limits and now_new < need:
        out(f"  ⚠️ Anki only shows {now_new} new cards a day, but {older_unseen} older unseen + {n_new} from today need {need}.")
        out(f"     Today's cards come last, so some will not show. In Anki: deck options, New cards/day, at least {need}.")
    for line in review_limit_warning(stats["due"], now_rev, n_new):
        out(line)
    shown = min(stats["review"] if offer_limits else stats["due"], limits[1])
    return {"stats": stats, "limits": limits, "secs": secs,
            "reviews": shown, "new": n_new, "carried": limits[2]}


def sync_anki(anki, out=print):
    anki("sync")
    out("\n🔄 Synced with AnkiWeb.")


def limits_only(anki, budget_min, ask=input, out=print, max_reviews=None, sync=True):
    """Just the limits step, for after the fact: size the daily limits for the new cards now in the
    deck (older unseen ones plus the lessons' cards), offer them with a y/N prompt, then sync."""
    query = f'deck:"{DECK}" is:new'
    total = len(anki("findCards", query=query))
    older = len(anki("findCards", query=query + " -tag:lesson-*"))
    out(f"📦 {total} new cards in the deck, {older} of them not from a lesson.")
    plan_anki(total - older, anki, budget_min, older, offer_limits=True, ask=ask, out=out, max_reviews=max_reviews)
    if sync:
        sync_anki(anki, out)


def finish_lesson(day, cards, date, anki, deck_words, mark_done, budget_min=25, set_limits=False, sync=True,
                  ask=input, out=print, max_reviews=None):
    """Add the cards, verify them, mark the day done, size the Anki time, and sync."""
    ok, n_new, older = add_cards(day, cards, date, anki, deck_words, mark_done, out)
    if not ok:
        return False
    plan_anki(n_new, anki, budget_min, older, offer_limits=set_limits, ask=ask, out=out, max_reviews=max_reviews)
    if sync:
        sync_anki(anki, out)
    return True
