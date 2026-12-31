"""The help page: every key, how to answer, and what each section is for.

The app shows it with ^G, the ❔ tab or :help; plain mode prints it for :help. The key lists come from
the app itself (tui.py passes them in), so the page always matches the bar.
"""
from lesson_flow import PLAN

SECTIONS = {
    "intro": "today's texts, new words and time plan",
    "warmup": "up to 6 items you missed in earlier lessons, if any are due",
    "reading": "a dialogue for each text, with comprehension questions",
    "words": "the cards that will be added to Anki",
    "grammar": "the grammar points, explained in English, with the pattern picked out",
    "practice": "retell cloze, fill in the blank, rearrange, translate, correct the sentence",
    "finish": "your score, adding the cards, the deck's limits, AnkiWeb sync",
    "anki": "for the time left of the 55 minutes",
}
ANSWERING = [
    ("Enter", "with nothing typed: skip the question, or continue at a pause"),
    ("Enter", "with text: send it; the bar says what will happen (answer, look up...)"),
    ("?", "alone, at a blank or after the grammar: show the pinyin"),
    ("?word", "look a word or sentence up, then back to the question"),
    ("word", "at a multiple-choice question or a pause, Chinese alone looks it up"),
    ("ok", "at a correction question: the sentence is already correct (also 对, 没问题)"),
    ("!", "flag a bad question; it isn't counted"),
    ("??question", "ask the tutor"),
    (":help", "this page"),
    (":ignore", "don't count this section's time (you were interrupted); it stays in the log"),
    (":q", "stop the lesson; the next run continues where you stopped"),
]


def table(pairs):
    width = max(len(key) for key, _ in pairs)
    return [f"   {key:<{width}}  {what}" for key, what in pairs]


def lines(keys=None, names=None):
    """The page as lines of text. `keys` are the app's (key, what) pairs, None for plain mode;
    `names` maps a section to its (emoji, title)."""
    names = names or {**{k: (e, t) for k, e, t, _ in PLAN}, "finish": ("🏁", "Results"), "anki": ("🗂️", "Anki review")}
    out = ["❔  Help", "", "Answering"] + table(ANSWERING)
    if keys:
        out += ["", "Keys"] + table(keys)
        out += ["", "Mouse",
                "   Click a tab to look at that section, or a key in the bottom bar to use it.",
                "   The wheel or trackpad scrolls. Drag over text to select it: letting go copies it."]
    out += ["", "Sections"] + [f"   {names[k][0]} {names[k][1]}: {what}" for k, what in SECTIONS.items() if k in names]
    out += ["", "Good to know",
            "   Looked-up words already in your deck are made due today. Unknown ones are listed,",
            "   and at the end you choose which get a card.",
            "   Grey words are names of people and places, not study material.",
            "   An unfinished lesson continues where it stopped, the same day or the next.",
            "   Sleep timer: after 8 minutes with no key, click or message, a notice; after 10 the lesson",
            "   stops and saves your place. That wait is logged as a break and not counted as study time."]
    return out
