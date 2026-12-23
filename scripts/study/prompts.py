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
    A numbered title also has `progress`, such as (3, 7)."""

    def __new__(cls, text, short=None, actions=(), progress=None):
        self = super().__new__(cls, text)
        self.short = str(text) if short is None else short
        self.actions = tuple(actions)
        self.progress = progress
        return self


def indent(line, by="   "):
    """The line indented, keeping its short form and actions."""
    if isinstance(line, Prompt):
        return Prompt(by + line, by + line.short if line.short else "", line.actions)
    return by + line
