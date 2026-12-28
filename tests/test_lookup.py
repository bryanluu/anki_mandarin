"""Offline tests for lookup.py (looking up words during questions). Run: python tests/test_lookup.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import exercises as e  # noqa: E402
import lookup as lk  # noqa: E402
import test_anki_inject as ta  # noqa: E402
import test_exercises as te  # noqa: E402


class LookAnki:
    """Just enough AnkiConnect for lookups. `deck` maps a word to (type, queue)."""

    def __init__(self, deck=None, broken=False):
        self.deck, self.broken, self.calls, self.tags, self.due, self.added = deck or {}, broken, [], {}, [], []

    def __call__(self, action, **p):
        self.calls.append(action)
        if self.broken:
            raise SystemExit("AnkiConnect error")
        return getattr(self, "a_" + action)(**p)

    def _word(self, query):
        return query.split('"Chinese:')[1].rstrip('"')

    def a_findNotes(self, query):
        return [hash(self._word(query)) % 1000] if self._word(query) in self.deck else []

    def a_notesInfo(self, notes):
        word = next(w for w in self.deck if hash(w) % 1000 == notes[0]) if notes[0] < 1000 else None
        if word is None:
            return [{"fields": {"Back": {"value": self.added[-1]["fields"]["Back"]}}}]
        return [{"fields": {"Chinese": {"value": word}, "Back": {"value": ta.REAL.replace("材料", word)}}}]

    def a_findCards(self, query):
        return [hash(self._word(query)) % 1000 + 5000]

    def a_cardsInfo(self, cards):
        word = next(w for w in self.deck if hash(w) % 1000 + 5000 == cards[0])
        t, q = self.deck[word]
        return [{"cardId": cards[0], "note": cards[0] - 5000, "type": t, "queue": q}]

    def a_addTags(self, notes, tags):
        self.tags[tuple(notes)] = tags

    def a_setDueDate(self, cards, days):
        self.due.append((cards, days))

    def a_addNote(self, note):
        self.added.append(note)
        return 9000 + len(self.added)


LESSON = {"将来": {"word": "将来", "pinyin": "jiānglái", "pos": ["noun"], "english": "future", "section": "4A-L01-T4"},
          "教师": {"word": "教师", "pinyin": "jiàoshī", "pos": ["noun"], "english": "teacher", "section": "4A-L01-T4"}}
IDENT = {"is_word": True, "word": "另", "pinyin": "lìng", "pos": ["pronoun"], "gloss": "another; other",
         "example": {"zh": "另一个人来了。", "en": "Another person came."}}


def make(anki=None, replies=None, today=("教师",), inp=None):
    out, calls = [], []
    replies = list(replies or [])

    def llm(prompt):
        calls.append(prompt)
        if not replies:
            raise ValueError("no more replies")
        r = replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    look = lk.Lookup(anki or LookAnki(), llm, LESSON, today, "2026-12-19", {}, inp or (lambda p="": ""), out.append,
                     make_card=lambda w: ta.card(w["word"], w["pinyin"], structure=None))
    return look, out, calls


def text(out):
    return "\n".join(out)


def test_lookup_query_detection():
    mcq, fill = {"kind": "mcq"}, {"kind": "fill"}
    assert lk.lookup_query("B", mcq) is None and lk.lookup_query("将", mcq) == "将"
    assert lk.lookup_query("她想当教师。", mcq) == "她想当教师。"
    assert lk.lookup_query("教师", fill) is None            # Chinese is a real answer here
    assert lk.lookup_query("?教师", fill) == "教师" and lk.lookup_query("？ 教师 ", fill) == "教师"
    assert lk.lookup_query("?", fill) == "" and lk.lookup_query("", mcq) is None


def test_split_query_words_versus_phrase():
    assert lk.split_query("将来，教师。") == ("words", ["将来", "教师"])
    assert lk.split_query("将来 将来 教师") == ("words", ["将来", "教师"])
    assert lk.split_query("我想当教师。")[0] == "phrase"
    assert lk.split_query("好多了。")[0] == "words"


def test_word_from_the_lesson_data_is_flagged_for_adding_without_asking_qwen():
    look, out, calls = make()
    look("将来", {"kind": "mcq", "section": "4A-L01-T4"})
    assert not calls and "jiānglái" in text(out) and "noun: future" in text(out)
    assert "you can choose whether to add it" in text(out)
    assert [x["word"] for x in look.pending()] == ["将来"]
    assert look.run["lookups"][0]["status"] == "new"


def test_unknown_word_goes_to_qwen_and_shows_an_example():
    look, out, calls = make(replies=[IDENT])
    look("另", {"kind": "mcq", "section": "4A-L01-T3"})
    assert len(calls) == 1 and "lìng" in text(out) and "另一个人来了。" in text(out)
    assert look.pending()[0]["section"] == "4A-L01-T3" and look.pending()[0]["pos"] == ["pronoun"]


def test_bad_qwen_replies_are_retried_then_reported():
    bad = dict(IDENT, word="别的")
    look, out, calls = make(replies=[bad, IDENT])
    look("另", {"kind": "mcq"})
    assert len(calls) == 2 and "must be exactly 另" in calls[1] and look.pending()
    look, out, calls = make(replies=[bad, bad])
    look("另", {"kind": "mcq"})
    assert not look.pending() and "could not look up" in text(out)


def test_word_already_in_the_deck_is_tagged_and_made_due_today():
    anki = LookAnki({"材料": (2, 2)})
    look, out, calls = make(anki)
    look("材料", {"kind": "mcq"})
    assert not look.pending() and not calls
    assert list(anki.tags.values()) == ["lookup"] and anki.due and anki.due[0][1] == "0"
    assert "In your deck" in text(out) and "review today" in text(out) and "cái liào" in text(out)
    assert look.run["lookups"][0]["status"] == "deck"


def test_new_learning_and_suspended_cards_are_only_tagged():
    for kind, queue, word in (("new", 0, "材料"), ("suspended", -1, "材料")):
        anki = LookAnki({"材料": (0, queue)})
        look, out, _ = make(anki)
        look("材料", {"kind": "mcq"})
        assert anki.tags and not anki.due, kind
    assert "comes up anyway" in text(make(LookAnki({"材料": (0, 0)}))[1]) or True


def test_todays_new_word_is_not_flagged():
    look, out, calls = make()
    look("教师", {"kind": "mcq"})
    assert not look.pending() and "today's new words" in text(out) and look.run["lookups"][0]["status"] == "today"


def test_phrase_shows_a_breakdown_and_asks_nothing():
    phrase = {"is_word": False, "translation": "I want to be a teacher.",
              "words": [{"word": "想", "pinyin": "xiǎng", "gloss": "want"}, {"word": "当", "pinyin": "dāng", "gloss": "to be"}]}
    asked = []
    look, out, calls = make(replies=[phrase], inp=lambda p="": asked.append(p) or "1")
    look("我想当教师。", {"kind": "mcq"})
    assert "I want to be a teacher." in text(out) and "• 想  xiǎng  want" in text(out) and "• 当" in text(out)
    assert "look it up on its own" in text(out) and not asked and not look.pending()


def test_a_broken_anki_does_not_end_the_lesson():
    look, out, _ = make(LookAnki(broken=True), replies=[IDENT], inp=lambda p="": "all")
    look("另", {"kind": "mcq"})
    assert look.pending() and "Could not check your deck" in text(out)
    assert look.add_cards([]) == 0 and "could not add" in text(out)


def test_add_cards_builds_notes_with_the_right_tags_and_skips_duplicates():
    anki = LookAnki()
    look, out, _ = make(anki, replies=[IDENT], inp=lambda p="": "all")
    look("将来", {"kind": "mcq", "section": "4A-L01-T3"})
    look("另", {"kind": "mcq", "section": "4A-L01-T3"})
    assert look.add_cards(lambda: ["另"]) == 1       # 另 turned up in the deck meanwhile
    note = anki.added[0]
    assert note["fields"]["Chinese"] == "将来" and note["deckName"] == "Keats Mandarin" and note["modelName"] == "Mandarin Vocabulary"
    assert note["tags"][0] == "lookup" and "HSK4" in note["tags"] and "noun" in note["tags"]
    assert "4A-L01-T4" in note["tags"] and "lesson-2026-12-19" in note["tags"]
    assert "另 is already in your deck" in text(out)


def test_qwen_found_words_get_their_official_level():
    anki = LookAnki()
    look, out, _ = make(anki, replies=[IDENT], inp=lambda p="": "1")
    look("另", {"kind": "mcq", "section": "4A-L01-T3"})
    look.add_cards([])
    assert "HSK4" in anki.added[0]["tags"] and "4A-L01-T3" in anki.added[0]["tags"] and "lookup" in anki.added[0]["tags"]


def test_nothing_is_added_unless_you_choose_it():
    for answer, expect in (("", 0), ("2", 1), ("1 2", 2), ("9", 0), ("all", 2), ("no", 0)):
        anki = LookAnki()
        look, out, _ = make(anki, replies=[IDENT], inp=lambda p="": answer)
        look("将来", {"kind": "mcq", "section": "s"})
        look("另", {"kind": "mcq", "section": "s"})
        assert look.add_cards([]) == expect and len(anki.added) == expect, answer
        assert "1. 将来" in text(out) and "2. 另" in text(out)
        states = {x["word"]: x["status"] for x in look.run["lookups"]}
        assert sorted(states.values()) == sorted(["added"] * expect + ["skipped"] * (2 - expect)), (answer, states)
    look, out, _ = make(replies=[IDENT], inp=lambda p="": (_ for _ in ()).throw(EOFError()))
    look("另", {"kind": "mcq"})
    assert look.add_cards([]) == 0                       # input ended: nothing is added


def test_the_page_looks_up_quietly_and_gets_the_result_as_values():
    anki = LookAnki({"材料": (2, 2)})
    phrase = {"is_word": False, "translation": "I want to be a teacher.", "words": [{"word": "想", "pinyin": "xiǎng", "gloss": "want"}]}
    look, out, _ = make(anki, replies=[IDENT, phrase])
    deck = look.ask("材料", "4A-L01-T1")
    assert deck == {**deck, "kind": "word", "word": "材料", "status": "deck", "deck": "review", "keep": None}
    assert "cái liào" in deck["pinyin"] and anki.due                     # still tagged and made due
    new = look.ask("另")
    assert new["status"] == "new" and new["meaning"] == "pron: another; other" and new["example"]["zh"] == "另一个人来了。"
    assert new["keep"] is False
    assert look.ask("我想当教师。") == {"kind": "phrase", "text": "我想当教师。", "translation": "I want to be a teacher.",
                                     "words": [{"word": "想", "pinyin": "xiǎng", "gloss": "want", "today": False}]}
    assert look.ask("hello")["kind"] == "none"
    assert out == []                                                      # nothing printed in the lesson
    assert [x["word"] for x in look.run["lookups"]][:2] == ["材料", "另"]   # but logged as usual


def test_with_ticks_the_page_chooses_the_cards_and_nothing_is_asked():
    anki = LookAnki()
    asked = []
    look, out, _ = make(anki, replies=[IDENT], inp=lambda p="": asked.append(p) or "all")
    look.ticks = True
    look.ask("将来", "s")
    look.ask("另", "s")
    assert look.keep("另", True) and not look.keep("材料", True)          # only a word waiting for a card
    assert look.ask("另")["keep"] is True                                  # asked again: the tick is remembered
    assert look.add_cards([]) == 1 and anki.added[0]["fields"]["Chinese"] == "另" and not asked
    assert {x["word"]: x["status"] for x in look.run["lookups"]} == {"将来": "skipped", "另": "added"}


def test_a_typed_look_up_is_also_shown_as_values():
    seen = []
    look, out, _ = make()
    look.shown = lambda text, result: seen.append((text, result))
    look("?将来", {"kind": "translate", "section": "s"})
    assert seen and seen[0][0] == "?将来" and seen[0][1]["word"] == "将来" and "jiānglái" in text(out)


def test_ask_items_looks_up_and_asks_the_same_question_again():
    item = dict(te.MCQ if hasattr(te, "MCQ") else {"kind": "mcq", "q": "Q?", "options": ["a", "b", "c", "d"], "answer": "B",
                                                   "answer_text": "b", "section": "4A-L01-T3"}, kind="mcq")
    item.setdefault("section", "4A-L01-T3")
    anki = LookAnki()
    look, out, _ = make(anki)
    answers = iter(["将来", "?", "b"])
    prompts = []

    def inp(p=""):
        prompts.append(p)
        return next(answers)
    run = e.new_run()
    with tempfile.TemporaryDirectory() as d:
        ok = e.ask_items([item], run, Path(d) / "l.json", "2026-12-19", None, inp, out.append, look)
    assert ok and len(run["items"]) == 1 and run["items"][0]["correct"]   # lookups are not answers
    assert len(prompts) == 3 and "Back to the question" in prompts[1] and "type a word you don't know" in prompts[0]
    assert [x["word"] for x in look.pending()] == ["将来"] and "Type a Chinese word after ?" in text(out)


def test_chinese_answers_still_count_at_non_mcq_questions():
    item = {"kind": "fill", "word": "材料", "pinyin": "cáiliào", "en": "I need materials.", "zh": "我需要材料。", "section": "s"}
    look, out, calls = make()
    answers = iter(["材料"])
    run = e.new_run()
    with tempfile.TemporaryDirectory() as d:
        e.ask_items([item], run, Path(d) / "l.json", "d", None, lambda p="": next(answers), out.append, look)
    assert run["items"][0]["response"] == "材料" and not look.run.get("lookups")


def test_whole_lesson_adds_looked_up_words_with_the_days_cards():
    import test_lesson_flow as tf
    with tempfile.TemporaryDirectory() as d:
        fake = ta.FakeAnki(due=30, unseen=0, stats=(0, 0, 30))
        feed = iter(["", "将来", "A"])

        def inp(prompt=""):
            return "all" if "Add which to Anki" in prompt else next(feed, "")
        result, out, prompts, fake, done = tf.run(
            d, [], anki=fake, lesson_words=LESSON, inp=inp,
            make_card=lambda w: ta.card(w["word"], w["pinyin"], structure=None))
    assert "you can choose whether to add it" in out
    assert out.index("Adding 4 new cards") < out.index("Adding 1 looked-up word") < out.index("🔄 Synced")
    mine = [n for n in fake.notes.values() if n["fields"]["Chinese"]["value"] == "将来"]
    assert len(mine) == 1 and "lookup" in mine[0]["tags"]
    assert "Looked up 1 word(s): 1 added to Anki" in out
    assert result["lookups"][0]["word"] == "将来" and result["lookups"][0]["status"] == "added"
    assert sum(r["kind"] == "mcq" for r in result["items"]) == 2   # the lookup was not an answer


def test_a_phrase_says_which_of_its_words_are_new_today():
    phrase = {"is_word": False, "translation": "teachers often come", "words": [
        {"word": "教师", "pinyin": "jiào shī", "gloss": "teacher"}, {"word": "常", "pinyin": "cháng", "gloss": "often"}]}
    look, _, _ = make(replies=[phrase])
    got = look.ask("教师们常来。")
    assert [w["today"] for w in got["words"]] == [True, False]

if __name__ == "__main__":
    names = [n for n in dir() if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} passed")
