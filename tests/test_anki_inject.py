"""Offline tests for anki_inject.py with a fake AnkiConnect. Run: python tests/test_anki_inject.py"""
import copy
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
import ai_lesson as a  # noqa: E402
import anki_inject as k  # noqa: E402


def card(word, pinyin, pos=("noun",), gloss=("material; materials",), examples=None, structure=None, note=None, context=()):
    return {"word": word, "pinyin": pinyin, "pos": list(pos),
            "meanings": [{"pos": p, "gloss": g} for p, g in zip(pos, gloss)],
            "structure": structure, "note": note, "context": list(context),
            "examples": examples or [{"zh": "这种材料很轻。", "en": "This material is very light."},
                                     {"zh": "我需要为这个项目买一些材料。", "en": "I need to buy some materials for this project."}]}


# What a real card of the deck looks like (copied from the deck for 材料)
REAL = ('<div class="card-single" data-word="材料" data-pinyin="cái liào" data-meaning="material; materials" data-pos="noun">'
        '<div class="card-header" style="text-align:center; font-size:24px; margin-bottom:10px;">'
        '<span class="pinyin"><b>cái liào</b></span> <span class="meaning">[noun: material; materials]</span></div><hr>'
        '<div class="card-body" style="text-align:left; font-size:18px;">'
        '<div class="section examples" style="text-align:left; font-size:18px; margin-bottom:8px; ">'
        '<b>Examples:</b><br>• 这种材料很轻。 (This material is very light.)<br>'
        '• 我需要为这个项目买一些材料。 (I need to buy some materials for this project.)</div></div></div>')


class FakeAnki:
    def __init__(self, reviews=(), due=0, unseen=0, stats=(0, 0, 0), cfg=(20, 200), sharers=0, tamper=False, clone_ok=True):
        self.notes, self.calls, self.tamper, self.clone_ok = {}, [], tamper, clone_ok
        self.reviews, self.due, self.unseen, self.stats = list(reviews), due, unseen, stats
        self.cfgs = {1: {"id": 1, "name": "Default", "new": {"perDay": cfg[0]}, "rev": {"perDay": cfg[1]}}}
        self.deck_cfg = {"Keats Mandarin": 1, **{f"Other {i}": 1 for i in range(sharers)}}

    def __call__(self, action, **p):
        self.calls.append(action)
        return getattr(self, "a_" + action)(**p)

    def a_addNote(self, note):
        nid = 100 + len(self.notes)
        tags = list(note["tags"]) + (["extra"] if self.tamper else [])
        self.notes[nid] = {"fields": {f: {"value": v} for f, v in note["fields"].items()}, "tags": tags}
        return nid

    def a_findNotes(self, query):
        m = re.search(r"nid:([\d,]+)", query)
        return [i for i in map(int, m.group(1).split(","))] if m and all(int(i) in self.notes for i in m.group(1).split(",")) \
            else ([int(i) for i in m.group(1).split(",") if int(i) in self.notes] if m else list(self.notes))

    def a_notesInfo(self, notes):
        return [self.notes[i] for i in notes]

    def a_cardReviews(self, deck, startID):
        return self.reviews

    def a_getDeckStats(self, decks):
        return {"1": {"new_count": self.stats[0], "learn_count": self.stats[1], "review_count": self.stats[2]}}

    def a_findCards(self, query):
        return [0] * (self.due if "is:review" in query else self.unseen)

    def a_deckNames(self):
        return list(self.deck_cfg)

    def a_getDeckConfig(self, deck):
        return copy.deepcopy(self.cfgs[self.deck_cfg[deck]])

    def a_cloneDeckConfigId(self, name, cloneFrom):
        if not self.clone_ok:
            return False
        nid = max(self.cfgs) + 1
        self.cfgs[nid] = {**copy.deepcopy(self.cfgs[cloneFrom]), "id": nid, "name": name}
        return nid

    def a_setDeckConfigId(self, decks, configId):
        for d in decks:
            self.deck_cfg[d] = configId
        return True

    def a_saveDeckConfig(self, config):
        self.cfgs[config["id"]] = config
        return True

    def a_sync(self):
        return None


def day_with(*words):
    sec = a.Section(id="4A-L01-T1", lesson=1, text=1, text_type="dialogue", scene="s", grammar=None,
                    words=[{"word": w, "pinyin": "x", "pos": ["noun"], "english": "e"} for w in words])
    return a.Day([sec], sec.words, [], [])


def test_space_pinyin():
    assert k.space_pinyin("奖学金", "jiǎngxuéjīn") == ("jiǎng xué jīn", None)
    assert k.space_pinyin("奖学金", "jiǎng xué jīn") == ("jiǎng xué jīn", None)
    assert k.space_pinyin("可能", "kěnéng") == ("kě néng", None)
    assert k.space_pinyin("天安门", "tiān'ānmén") == ("tiān ān mén", None)
    assert k.space_pinyin("一下儿", "yīxiàr") == ("yī xiàr", None)
    assert k.space_pinyin("女儿", "nǚér") == ("nǚ ér", None)
    assert k.space_pinyin("证", "zhèng") == ("zhèng", None)
    assert k.space_pinyin("经济", "jīngjì")[0] == "jīng jì"
    assert k.space_pinyin("经济", "jīnɡjì")[0] == "jīng jì"  # the look-alike g is replaced
    text, warn = k.space_pinyin("经济", "xyz")
    assert warn and text == "xyz"


def test_card_html_matches_the_deck():
    assert k.card_html(card("材料", "cái liào"), "cái liào") == REAL


def test_card_html_structure_note_multipos_and_escaping():
    c = card("加油", "jiā yóu", pos=("verb", "noun"), gloss=("cheer on", "oil & fuel"), structure="给 + sb + 加油",
             note='Say "go for it"', context=("spoken",))
    out = k.card_html(c, "jiā yóu")
    assert 'data-pos="verb;noun"' in out and "[verb: cheer on; noun: oil &amp; fuel]" in out
    assert out.index("Structure:") < out.index("Examples:") < out.index("Note:")
    assert 'data-meaning="cheer on; oil &amp; fuel"' in out and out.count("<div") == out.count("</div>")


def test_tags():
    c = card("加油", "jiā yóu", pos=("verb",), gloss=("cheer",), context=("spoken",))
    assert k.card_tags(c, "4A-L01-T2", "2026-12-18") == ["HSK4", "verb", "spoken", "4A-L01-T2", "lesson-2026-12-18"]
    assert not any(t.startswith("HSK") for t in k.card_tags(card("一大早", "yí dà zǎo"), "4A-L01-T2", "2026-12-18"))


def test_inject_skips_existing_and_verifies():
    day = day_with("材料", "加油")
    cards = {"材料": card("材料", "cáiliào"), "加油": card("加油", "jiāyóu", pos=("verb",), gloss=("cheer",))}
    fake = FakeAnki()
    res = k.inject(day, cards, "2026-12-18", fake, deck_words=["加 油"], out=lambda *_: None)  # normalised compare
    assert [w for w, _ in res["added"]] == ["材料"] and res["skipped"] == ["加油"]
    assert fake.notes[100]["fields"]["Back"]["value"] == REAL and fake.notes[100]["fields"]["Chinese"]["value"] == "材料"
    assert k.verify(day, cards, "2026-12-18", fake, res["added"]) == []


def test_verify_catches_tampering():
    day = day_with("材料")
    cards = {"材料": card("材料", "cáiliào")}
    fake = FakeAnki(tamper=True)
    res = k.inject(day, cards, "2026-12-18", fake, [], out=lambda *_: None)
    problems = k.verify(day, cards, "2026-12-18", fake, res["added"])
    assert problems and "tags" in problems[0]
    fake.notes[100]["fields"]["Back"]["value"] += "<b>"
    assert any("HTML differs" in p for p in k.verify(day, cards, "2026-12-18", fake, res["added"]))


def test_review_seconds_uses_history_only_with_enough_samples():
    rows = [[1, 1, 0, 3, 5, 1, 2500, 6000, 1] for _ in range(25)] + [[1, 1, 0, 3, 5, 1, 2500, 90000, 1]]
    assert k.review_seconds(FakeAnki(reviews=rows))[0] == 6.0
    assert k.review_seconds(FakeAnki(reviews=rows[:5])) == (k.DEFAULT_REVIEW_S, k.DEFAULT_LEARN_S, 5)
    learn = [[1, 1, 0, 3, 5, 1, 2500, 20000, 0] for _ in range(25)]
    assert k.review_seconds(FakeAnki(reviews=learn))[1] == 20.0


def test_plan_limits():
    secs = (8.0, 12.0, 100)
    stats = {"new": 0, "learn": 0, "review": 0, "due": 50, "unseen": 8}
    # 25 min = 1500s; 8 new cost 8*36 = 288s; 1212s / 8 = 151 reviews fit, so all 50 are allowed
    assert k.plan_limits(stats, 8, secs, 25, 10, 20) == (10, 50, 0)  # keeps the new limit, raises reviews to due
    assert k.plan_limits(dict(stats, due=400), 8, secs, 25, 5, 200) == (8, 151, 249)
    assert k.plan_limits(dict(stats, due=400, learn=10), 8, secs, 25, 5, 200)[1] < 151  # learning cards use time


def test_apply_limits_own_preset_when_shared_and_prompts():
    fake = FakeAnki(cfg=(20, 200), sharers=2)
    out = []
    assert k.apply_limits(fake, 8, 100, ask=lambda p: (out.append(p), "y")[1], out=lambda *_: None)
    assert "shared with 2 other deck" in out[0]
    assert fake.deck_cfg["Keats Mandarin"] == 2 and fake.deck_cfg["Other 0"] == 1
    assert fake.cfgs[2]["new"]["perDay"] == 8 and fake.cfgs[2]["rev"]["perDay"] == 100
    assert fake.cfgs[1]["new"]["perDay"] == 20 and fake.cfgs[1]["rev"]["perDay"] == 200  # shared preset untouched


def test_apply_limits_unshared_edits_in_place_and_declining_changes_nothing():
    fake = FakeAnki(cfg=(20, 200))
    assert not k.apply_limits(fake, 8, 100, ask=lambda p: "n", out=lambda *_: None)
    assert fake.cfgs[1]["new"]["perDay"] == 20 and "saveDeckConfig" not in fake.calls
    assert k.apply_limits(fake, 8, 100, ask=lambda p: "yes", out=lambda *_: None)
    assert fake.cfgs[1]["new"]["perDay"] == 8 and "cloneDeckConfigId" not in fake.calls
    assert not k.apply_limits(fake, 8, 100, ask=lambda p: 1 / 0, out=lambda *_: None)  # already right: no prompt


def test_apply_limits_clone_failure_leaves_shared_preset_alone():
    fake = FakeAnki(sharers=1, clone_ok=False)
    assert not k.apply_limits(fake, 8, 100, ask=lambda p: "y", out=lambda *_: None)
    assert fake.cfgs[1]["new"]["perDay"] == 20


def test_finish_lesson_full_flow_marks_done_and_syncs():
    day = day_with("材料")
    cards = {"材料": card("材料", "cáiliào")}
    fake = FakeAnki(due=30, unseen=1, stats=(1, 0, 30))
    done, lines = [], []
    assert k.finish_lesson(day, cards, "2026-12-18", fake, [], done.extend, 25, True, True, ask=lambda p: "y", out=lines.append)
    text = "\n".join(lines)
    assert done == ["4A-L01-T1"] and "Verified 1 added" in text and "Estimated time" in text
    assert fake.calls.index("addNote") < fake.calls.index("sync") and fake.calls[-1] == "sync"
    assert fake.calls.count("saveDeckConfig") == 0  # 30 reviews already fit under the current limits: nothing to change


def test_finish_lesson_failed_verification_does_not_mark_done_or_sync():
    day = day_with("材料")
    fake = FakeAnki(tamper=True)
    done = []
    assert not k.finish_lesson(day, {"材料": card("材料", "cáiliào")}, "d", fake, [], done.extend, out=lambda *_: None)
    assert done == [] and "sync" not in fake.calls


def test_no_sync_flag_and_unseen_warning():
    day = day_with("材料")
    fake = FakeAnki(unseen=40, stats=(20, 0, 10), due=10)
    lines = []
    k.finish_lesson(day, {"材料": card("材料", "cáiliào")}, "d", fake, [], lambda ids: None, sync=False, out=lines.append)
    assert "sync" not in fake.calls and any("may queue ahead of today" in x for x in lines)


def test_preview_writes_nothing():
    day = day_with("材料")
    fake = FakeAnki(due=5)
    k.preview(day, {"材料": card("材料", "cáiliào")}, "d", fake, [], 25, out=lambda *_: None)
    assert not {"addNote", "saveDeckConfig", "sync", "setDeckConfigId", "cloneDeckConfigId"} & set(fake.calls)


def test_one_lesson_day_reads_as_one_day():
    assert k.day_done_line(["4A-L05-T1", "4A-L05-T2"]) == "Lesson day done: texts 4A-L05-T1 and 4A-L05-T2"
    assert k.day_done_line(["4A-L05-T1"]) == "Lesson day done: text 4A-L05-T1"

if __name__ == "__main__":
    names = [n for n in list(globals()) if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} passed")
