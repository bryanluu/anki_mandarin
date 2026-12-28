"""Dictation slips: a typed character that sounds like the one meant (宽 kuān typed as 款 kuǎn).

Bryan dictates his answers, so a wrong character is often the dictation's mishearing, not his Chinese.
Before an answer is marked, a character that differs from the solution but sounds the same, or close,
gets a choice of similar-sounding characters (with the right one among them, so it isn't given away).
With no solution (the tutor, a typed look-up), a character is a suspect when swapping it for a
similar-sounding one turns an unknown word into one on the HSK list.

The sounds come from the official HSK 3.0 list (data/reference/hsk30_vocabulary.csv): about 11,000 words
with their pinyin, enough to know how most characters a learner types are read.
"""
import csv
import difflib
import random
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

VOCABULARY = Path(__file__).resolve().parents[2] / "data" / "reference" / "hsk30_vocabulary.csv"
CJK = re.compile(r"[\u4e00-\u9fff]")
CHOICES = 5  # characters offered for one slip, the typed one and the right one among them
CLOSE_INITIALS = [{"g", "k"}, {"d", "t"}, {"b", "p"}, {"z", "zh"}, {"c", "ch"}, {"s", "sh"}, {"j", "q"}, {"n", "l"},
                  {"f", "h"}, {"zh", "j"}, {"ch", "q"}, {"sh", "x"}]
CLOSE_FINALS = [{"an", "ang"}, {"en", "eng"}, {"in", "ing"}, {"uan", "uang"}, {"ian", "iang"}, {"uan", "uai"},
                {"an", "ai"}, {"ou", "uo"}, {"ie", "ue"}, {"un", "ong"}, {"eng", "ong"}]
INITIALS = sorted(["b", "p", "m", "f", "d", "t", "n", "l", "g", "k", "h", "j", "q", "x", "zh", "ch", "sh", "r",
                   "z", "c", "s", "y", "w"], key=len, reverse=True)


def toneless(syllable):
    """kuǎn -> kuan, nǚ -> nv: the sound without its tone."""
    plain = unicodedata.normalize("NFD", syllable.lower()).replace("u\u0308", "v")
    return "".join(c for c in plain if not unicodedata.combining(c))


def split_sound(sound):
    """kuan -> ("k", "uan"); an -> ("", "an")."""
    for initial in INITIALS:
        if sound.startswith(initial) and len(sound) > len(initial):
            return initial, sound[len(initial):]
    return "", sound


def close(a, b):
    """Two toneless sounds a dictation could mix up: the same, or one step apart (initial or final)."""
    if a == b:
        return True
    (ia, fa), (ib, fb) = split_sound(a), split_sound(b)
    return (fa == fb and {ia, ib} in CLOSE_INITIALS) or (ia == ib and {fa, fb} in CLOSE_FINALS)


def syllables(pinyin, count, known):
    """Split a word's pinyin ("bàba", "xī'ān") into `count` syllables found in `known`, or None."""
    parts = [p for p in re.split(r"[\s'’]+", pinyin.strip()) if p]

    def split(text, n):
        if n == 1:
            return [text] if toneless(text) in known else None
        for cut in range(min(6, len(text) - 1), 0, -1):
            head = text[:cut]
            if toneless(head) in known and (rest := split(text[cut:], n - 1)):
                return [head, *rest]
        return None
    if len(parts) == count:
        return parts
    return split("".join(parts), count) if parts else None


@lru_cache(maxsize=1)
def index(path=VOCABULARY):
    """(sounds of each character, characters of each sound in list order, the words on the list)."""
    rows = []
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            word, pinyin = row["词语"].strip(), row["拼音"].strip()
            if word and pinyin and all(CJK.match(c) for c in word):
                rows.append((word, pinyin))
    known = {toneless(p) for w, p in rows if len(w) == 1}
    sounds, by_sound = {}, {}

    def note(char, syllable):
        sound = toneless(syllable)
        sounds.setdefault(char, {}).setdefault(sound, syllable)
        chars = by_sound.setdefault(sound, [])
        if char not in chars:
            chars.append(char)
    for word, pinyin in rows:  # single characters first: their readings are the main ones
        if len(word) == 1:
            note(word, pinyin.split()[0])
    for word, pinyin in rows:
        if len(word) > 1 and (parts := syllables(pinyin, len(word), known)):
            for char, syllable in zip(word, parts):
                if toneless(syllable) != "r":  # erhua
                    note(char, syllable)
    return sounds, by_sound, {w for w, _ in rows}


def sounds_of(char):
    return index()[0].get(char, {})


def sound_alike(a, b):
    return any(close(x, y) for x in sounds_of(a) for y in sounds_of(b))


def choices(typed, meant, seed=""):
    """CHOICES characters, typed and meant among them, the rest sounding like them: [(char, pinyin)]."""
    sounds, by_sound, _ = index()
    picked = [typed, meant]
    near = [s for s in by_sound if any(close(s, m) for m in {*sounds_of(meant), *sounds_of(typed)})]
    same = [s for s in near if s in sounds_of(meant) or s in sounds_of(typed)]
    for group in (same, [s for s in near if s not in same]):
        for sound in group:
            for char in by_sound[sound][:3]:
                if len(picked) < CHOICES and char not in picked:
                    picked.append(char)
    random.Random(f"slip-{typed}-{meant}-{seed}").shuffle(picked)
    return [(c, next(iter(sounds_of(c).values()), "")) for c in picked]


def slips(typed, solution=None):
    """The characters in `typed` that may be dictation slips: [{"at", "typed", "choices": [[char, pinyin]]}].
    `at` is the character's index in `typed`. With a solution, a character that stands where the solution has
    a different, similar-sounding one; without, one whose swap makes an unknown word a known one."""
    found = {s["at"]: s for s in unknown_words(typed)}
    if solution:  # what matches the solution is right, whatever it sounds like
        right = {at for op, a1, a2, _, _ in matcher(typed, solution).get_opcodes() if op == "equal" for at in range(a1, a2)}
        found = {at: s for at, s in found.items() if at not in right}
        found.update({s["at"]: s for s in compared(typed, solution)})
    return [found[at] for at in sorted(found)]


def matcher(typed, solution):
    return difflib.SequenceMatcher(None, typed, solution, autojunk=False)


def compared(typed, solution):
    found = []
    for op, a1, a2, b1, b2 in matcher(typed, solution).get_opcodes():
        if op != "replace" or a2 - a1 != b2 - b1:
            continue
        for at, meant in zip(range(a1, a2), solution[b1:b2]):
            char = typed[at]
            if char != meant and CJK.match(char) and sound_alike(char, meant):
                found.append({"at": at, "typed": char, "choices": [list(c) for c in choices(char, meant, solution)]})
    return found


def unknown_words(typed):
    """Without a solution: a run of 2-4 characters that is no HSK word but becomes one when one character is
    swapped for a similar-sounding one. Characters that are part of a known word are left alone."""
    _, by_sound, words = index()
    covered = [False] * len(typed)
    for size in (4, 3, 2):
        for start in range(len(typed) - size + 1):
            if typed[start:start + size] in words:
                covered[start:start + size] = [True] * size
    found = {}
    for size in (2, 3, 4):
        for start in range(len(typed) - size + 1):
            chunk = typed[start:start + size]
            if not all(CJK.match(c) for c in chunk) or any(covered[start:start + size]):
                continue
            for offset, char in enumerate(chunk):
                at = start + offset
                if at in found or covered[at]:
                    continue
                for sound in sounds_of(char) or ():
                    swaps = [c for s in by_sound if close(s, sound) for c in by_sound[s] if c != char]
                    meant = next((c for c in swaps if chunk[:offset] + c + chunk[offset + 1:] in words), None)
                    if meant:
                        found[at] = {"at": at, "typed": char, "choices": [list(c) for c in choices(char, meant)]}
                        covered[start:start + size] = [True] * size  # one swap explains the whole run
                        break
                if covered[at]:
                    break
    return [found[at] for at in sorted(found)]
