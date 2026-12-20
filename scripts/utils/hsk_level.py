"""The official HSK 3.0 level of a word, as an Anki tag (HSK1 to HSK6, HSK7-9)."""
import csv
import json
import re
from functools import lru_cache

from utils.word_cover import PATH as COVER_PATH, key, load

LIST = COVER_PATH.with_name("hsk30_vocabulary.csv")
TAGS = {"一": "HSK1", "二": "HSK2", "三": "HSK3", "四": "HSK4", "五": "HSK5", "六": "HSK6", "七": "HSK7-9"}


@lru_cache(maxsize=1)
def levels():
    """{word: tag}. A word listed at several levels has its lowest. A card that covers a listed word
    (爬山 for 爬) or is a form of one (照相机 of 相机) gets that word's level, unless it is on the list itself."""
    found = {}
    with LIST.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):  # in order of level
            found.setdefault(key(re.sub(r"\d+$", "", r["词语"])), TAGS[r["级别"][0]])
    covering = {}
    for word, cards in load()[0].items():
        for card in cards:
            if key(word) in found and key(card) not in found:
                covering[key(card)] = min(covering.get(key(card), "HSK9"), found[key(word)])
    forms = json.loads(COVER_PATH.read_text(encoding="utf-8")).get("forms", {})
    return {**{key(card): found[key(word)] for card, word in forms.items()}, **covering, **found}


def level_tag(word):
    """The tag, or None if the word is not on the official list."""
    return levels().get(key(word))
