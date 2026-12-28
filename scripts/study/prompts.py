"""Text that knows its hints, so each screen can show them its own way.

Plain mode prints a Prompt like any other string, hints included. The full-screen app shows `short`
(the same text without the key hints) and puts `actions` in the bar at the bottom.
"""
STOP = (":q", "stop")
YES_NO = (("y", "yes"), ("n/Enter", "no"))  # the keys of a [y/N] question: y or yes, else no
# What a screen answers instead of you: nobody was there for STOP_AFTER (the sleep timer), or you chose
# "Stop the lesson" at its notice. The lesson stops; the time since the question is a break.
ASLEEP, GONE = "\x00asleep", "\x00gone"


class Prompt(str):
    """A string with `short`, the text without key hints, and `actions`, (what to type, what it does) pairs.
    A numbered title also has `progress`, such as (3, 7). `data` is what the text says, as plain values,
    for a screen that draws it its own way (the web page): a question's parts, or how an answer was judged.
    The other screens print the text and ignore it."""

    def __new__(cls, text, short=None, actions=(), progress=None, data=None):
        self = super().__new__(cls, text)
        self.short = str(text) if short is None else short
        self.actions = tuple(actions)
        self.progress = progress
        self.data = data
        return self


def with_data(prompt, data):
    """The same prompt carrying `data` (for the web page)."""
    return Prompt(str(prompt), prompt.short, prompt.actions, prompt.progress, data)


def indent(line, by="   "):
    """The line indented, keeping its short form, actions and data."""
    if isinstance(line, Prompt):
        return Prompt(by + line, by + line.short if line.short else "", line.actions, line.progress, line.data)
    return by + line
