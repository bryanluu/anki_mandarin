"""Words that need no card of their own, shared by the HSK analyzer and the lesson planner.

`data/reference/covered_words.json` holds:
    "covered": {word: [cards]}  the word is part of, or the same as, a word on one of these cards
    "known":   [words]          too easy or too clear from their parts for a card
    "forms":   {card: word}     cards that are a form of a listed word; only used for the HSK tag (hsk_level.py)
"""
import json
import re
from pathlib import Path

PATH = Path(__file__).resolve().parents[2] / "data" / "reference" / "covered_words.json"


def key(text):
    """Comparison key: no text in brackets, punctuation or spaces."""
    text = re.sub(r"[（(][^）)]*[）)]", "", str(text or ""))
    return re.sub(r"[^\w\u4e00-\u9fa5]", "", text)


def load(path=PATH):
    """(covered, known words)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data["covered"], set(data["known"])


def with_covered(deck, path=PATH):
    """The deck's words plus those that need no card. A covered word only counts if its card is there."""
    covered, easy = load(path)
    have = {key(w) for w in deck}
    extra = [w for w, cards in covered.items() if any(key(c) in have for c in cards)]
    return [*deck, *extra, *sorted(easy)]
