#!/usr/bin/env python3
# Migration-Date: 2026-12-18
"""
Fix weak POS tags: cards with no POS tag, or only expression/grammar.

Tags, header label and data-pos are changed together, using add_pos_prefix.py's
header builder. Cards that already have a real POS tag are only changed if listed in FIXES; where
the textbook disagrees with them, the dry run just lists the difference.

Sources, in order:
  1. polyphonic cards: the labels of their per-sense overrides
  2. OTHERS below (hand-picked)
  3. textbook POS from data/reference/hsk4_lessons_enriched.json

    python3 scripts/migrations/retag_pos.py           # dry run
    python3 scripts/migrations/retag_pos.py --apply   # write (backs up first)
"""
import argparse
import html
import json
import re
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import add_pos_prefix as apr  # noqa: E402

apr.LABELS.update({"particle": "part", "modal-verb": "mod"})
apr.TAG_NAMES.update({"part": "particle", "mod": "modal-verb"})
# Particles are no longer filed under "grammar" in polyphonic senses
apr.SENSE_OVERRIDES[("得", "de")] = "part: structural particle"
apr.SENSE_OVERRIDES[("着", "zhe")] = "part: ongoing action particle"

TEXTBOOK = apr.DATA_DIR / "reference" / "hsk4_lessons_enriched.json"
WEAK = {"expression", "grammar", "phrase"}

# Label alone = keep the card's meaning. "label: gloss | label: gloss" = explicit.
# Words not listed here (and not in the textbook) stay as they are.
OTHERS = {
    "身体": "noun", "绿茶": "noun", "弟弟": "noun", "轮": "noun", "警察": "noun",
    "上": "adj", "如果": "conj", "或者": "conj", "要是": "conj",
    "一些": "mw", "一点": "mw",  # CHECK: quantifiers, mw is the closest tag
    "只要": "conj", "而且": "conj",
    "多少": "pron", "怎么样": "pron", "什么": "pron", "怎么": "pron",
    "为什么": "pron", "自己": "pron", "这样": "pron", "多久": "pron",
    "那么": "pron", "有的": "pron",
    "不用": "adv", "有点": "adv", "最少": "adv", "原来": "adv", "大概": "adv",
    "终于": "adv", "到处": "adv", "马上": "adv", "本来": "adv",
    "应该": "mod", "能": "mod", "会": "mod",
    "的": "part", "吗": "part", "吧": "part", "呢": "part",
    "地，的， 得": "part",
    "一…就": "grammar", "又…又…": "grammar", "V来V去": "grammar", "V了V": "grammar",
    "越来越": "grammar", "快要……了": "grammar", "不了": "grammar",
    "噢": "interj", "喂": "interj",
    "一会儿": "noun",  # CHECK: textbooks differ on noun vs numeral-measure
    "明白": "verb: to understand | adj: clear",
    "突然": "adv: suddenly | adj: sudden",
    "小心": "verb", "无所谓": "verb", "恭喜": "verb",
    "除了": "prep", "为了": "prep", "根据": "prep",
    "可惜": "adj",
    "左右": "noun",  # CHECK
}

# Approved corrections for cards that already have a (wrong or incomplete) POS tag.
# Tags are set to exactly these labels.
FIXES = {
    "现在": "noun", "以前": "noun", "以后": "noun", "刚才": "noun", "当时": "noun",
    "敢": "mod", "愿意": "mod", "必须": "mod", "该": "mod",
    "要": "verb: to want | mod: will",
    "把": "mw: for graspable things | prep: marks the object before the verb",
    "在": "prep: at | verb: to be in",
    "到": "verb: to arrive | prep: to (a place)",
    "感冒": "noun: a cold | verb: to catch a cold",
    "比较": "adv: relatively; comparatively | verb: to compare",
    "站": "noun: station | verb: to stand",
    "滑": "adj: slippery | verb: to slide",
    "吃惊": "verb",
    "活动": "noun: activity; event | verb: to exercise; to move about",
    "暖和": "adj: warm | verb: to warm up",
    "等": "verb: to wait | part: etc.",
    "够": "verb: to be enough | adv: sufficiently",
    "费": "noun: fee; expense | verb: to spend",
    "保证": "verb: to ensure; to guarantee | noun: guarantee",
    "提前": "adv: in advance; ahead of time | verb: to bring forward",
    "负责": "verb: to be responsible for | adj: responsible",
    "乱": "adj: messy; in disorder | adv: randomly",
    "并": "conj: and; also | adv: actually (before a negative)",
    "免费": "adj: free (of charge) | verb: to waive the charge",
    "随便": "adj: casual; any | verb: to do as one pleases | conj: no matter",
    "亮": "adj: bright | verb: to light up",
    "尽管": "conj: although | adv: feel free to",
    "客气": "adj: polite | verb: to stand on ceremony",
    "能否": "mod: whether or not (one can)",
    "距离": "noun: distance | verb: to be apart from",
    "误会": "noun: misunderstanding | verb: to misunderstand",
    "专门": "adv: specially | adj: specialized",
    "计划": "noun: plan | verb: to plan",
    "光": "noun: light | adv: only; merely | adj: used up",
}
FIX_NOTES = {
    "把": "Also a preposition in 把-sentences, which put the object before the verb: "
          "我把书放在桌子上。 (I put the book on the table.)",
}
apr.NOTES.update(FIX_NOTES)


def meaning_of(back):
    m = re.search(r'data-meaning="([^"]*)"', back)
    return html.unescape(m.group(1)) if m else ""


def load_textbook():
    book = {}
    for lesson in json.loads(TEXTBOOK.read_text(encoding="utf-8")):
        for section in lesson["sections"]:
            for w in section["words"]:
                tags = book.setdefault(w["word"], [])
                tags += [p for p in (w.get("pos") or []) if p in apr.LABELS and p not in tags]
    return {w: t for w, t in book.items() if t}


def target(word, back, book):
    """Return (override spec or None, POS tags) for a weak card."""
    sense_labels = []
    for (w, _), spec in apr.SENSE_OVERRIDES.items():
        if w == word:
            sense_labels += [x for x in apr.pos_list(spec).split(";") if x not in sense_labels]
    if sense_labels:
        return None, [apr.TAG_NAMES[x] for x in sense_labels]

    if word in FIXES:
        spec = FIXES[word]
    elif word in OTHERS:
        spec = OTHERS[word]
    elif word in book:
        spec = "/".join(apr.LABELS[t] for t in book[word])
    else:
        return None
    if ":" not in spec:
        spec = f"{spec}: {meaning_of(back)}"
    labels = apr.pos_list(spec).split(";")
    return spec, [apr.TAG_NAMES[x] for x in labels]


def plan(notes, book):
    changes, review, differences = [], [], []
    for n in notes:
        fields = n["fields"]
        word = (fields.get("Chinese") or fields.get("Front"))["value"].strip()
        back = fields["Back"]["value"]
        have = [t for t in n["tags"] if t.lower() in apr.LABELS]
        real = [t.lower() for t in have if t.lower() not in WEAK]

        if real and word not in FIXES:
            missing = [t for t in book.get(word, []) if t not in real]
            if missing:
                differences.append(f"{word} | deck {real} | textbook {book[word]}")
            continue
        t = target(word, back, book)
        if not t:
            continue
        spec, new_tags = t
        if spec:
            apr.OVERRIDES[word] = spec
            if len(new_tags) > 1 and "|" not in spec:
                review.append(f"{word}: {new_tags} has no per-POS meanings, check the header")
        new_back = apr.convert(word, back, new_tags, [])
        if word in FIXES:
            new_back = apr.add_note(word, new_back)
        remove = [x for x in have if x.lower() not in new_tags]
        add = [x for x in new_tags if x not in [h.lower() for h in have]]
        if new_back != back or remove or add:
            changes.append({"id": n["noteId"], "word": word, "old_tags": n["tags"],
                            "back": back, "new_back": new_back, "remove": remove, "add": add})
    return changes, review, differences


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    book = load_textbook() if TEXTBOOK.exists() else {}
    if not book:
        print(f"Note: no textbook data at {TEXTBOOK}")
    notes = apr.anki("notesInfo", notes=apr.anki("findNotes", query=apr.QUERY))
    changes, review, differences = plan(notes, book)

    for c in changes:
        header = " / ".join(html.unescape(s) for s in re.findall(r'<span class="meaning">(.*?)</span>', c["new_back"]))
        print(f'{c["word"]} | remove {c["remove"]} add {c["add"]} | {header}')
    print(f"\n{len(changes)} notes would change.")
    print(f"\nNeeds review ({len(review)}):", *review, sep="\n")
    print(f"\nTextbook POS differs from deck, not changed ({len(differences)}):", *differences, sep="\n")

    if args.apply and changes:
        backup = apr.DATA_DIR / f"pos_retag_backup_{datetime.now():%Y%m%d_%H%M%S}.json"
        apr.DATA_DIR.mkdir(exist_ok=True)
        saved = {c["id"]: {"back": c["back"], "tags": c["old_tags"]} for c in changes}
        backup.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
        for c in changes:
            if c["new_back"] != c["back"]:
                apr.anki("updateNoteFields", note={"id": c["id"], "fields": {"Back": c["new_back"]}})
            if c["remove"]:
                apr.anki("removeTags", notes=[c["id"]], tags=" ".join(c["remove"]))
            if c["add"]:
                apr.anki("addTags", notes=[c["id"]], tags=" ".join(c["add"]))
        print(f"\nUpdated {len(changes)} notes. Backup: {backup}")
    elif not args.apply:
        print("\nDry run, nothing written.")


if __name__ == "__main__":
    sys.exit(main())
