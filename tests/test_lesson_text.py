"""Offline tests for lesson_text.py with a fake LLM. Run: python tests/test_lesson_text.py"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
import ai_lesson as a  # noqa: E402
import lesson_text as t  # noqa: E402


def w(word, pinyin="x"):
    return {"word": word, "pinyin": pinyin, "pos": ["noun"], "english": "e"}


def section(words, grammar=None, scene="在饭馆"):
    return a.Section(id="4A-L01-T1", lesson=1, text=1, text_type="dialogue",
                     scene=scene, grammar=grammar, words=words)


GOOD = {
    "dialogue": [{"speaker": "A", "zh": "你为什么不仅会做饭，而且会唱歌？", "en": "e"},
                 {"speaker": "B", "zh": "我喜欢材料和厨房。", "en": "e"},
                 {"speaker": "A", "zh": "真的吗？", "en": "e"},
                 {"speaker": "B", "zh": "是的，我每天都练习。", "en": "e"}],
    "mcqs": [{"q": "B喜欢什么？", "options": ["材料", "电影", "游泳", "跑步"], "answer": "A"},
             {"q": "B每天做什么？", "options": ["睡觉", "练习", "上课", "买菜"], "answer": "B"}],
}


def fake(*replies):
    queue, prompts = list(replies), []

    def llm(prompt):
        prompts.append(prompt)
        r = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(r, Exception):
            raise r
        return json.loads(json.dumps(r))
    llm.prompts = prompts
    return llm


GR = {"name": "递进复句", "pattern": "不仅……，而且……", "examples": ["a", "b", "c"]}


def test_grammar_markers():
    assert t.grammar_markers(GR) == [("不仅",), ("而且",)]
    assert t.grammar_markers({"name": "转折", "pattern": "不仅/不光……，还/而且……"}) == [("不仅", "不光"), ("还", "而且")]
    assert t.grammar_markers({"name": "可能补语", "pattern": "动词+得/不+了"}) == [("得", "不"), ("了",)]
    assert t.grammar_markers({"name": "x", "pattern": "说什么/怎么（着）也得×"}) == [("说什么", "怎么"), ("也得",)]
    pair = {"name": "来得及/来不及", "pattern": "来得及 / 来不及"}
    assert t.grammar_markers(pair) == [("来得及",)] and t.grammar_markers(pair, 1) == [("来不及",)]
    assert t.pattern_gap("我来不及了。", pair) == [] and t.pattern_gap("我走了。", pair) == ["来得及"]
    assert t.grammar_markers({"name": "兼语句", "pattern": "主语+使+宾语+动词短语"}) == [("使",)]
    assert t.grammar_markers({"name": "越……越……", "pattern": None}) == [("越",), ("越",)]
    assert t.grammar_markers({"name": "偶尔", "pattern": "None"}) == [("偶尔",)]
    assert t.grammar_markers(None) == []


def test_missing_markers_in_order():
    m = t.grammar_markers(GR)
    assert t.missing_markers("他不仅会做饭，而且会唱歌", m) == []
    assert t.missing_markers("他而且会做饭，不仅会唱歌", m) == ["而且"]
    assert t.missing_markers("他会做饭", m) == ["不仅", "而且"]


def test_good_dialogue_passes_and_options_are_shuffled_with_correct_letter():
    sec = section([w("材料"), w("练习")], GR)
    res, warns = t.generate_dialogue(sec, sec.words, fake(GOOD), seed="d1")
    assert warns == []
    for m in res["mcqs"]:
        assert m["options"]["ABCD".index(m["answer"])] == m["answer_text"]
    assert res["mcqs"][0]["answer_text"] == "材料" and res["mcqs"][1]["answer_text"] == "练习"
    again, _ = t.generate_dialogue(sec, sec.words, fake(GOOD), seed="d1")
    assert again == res  # deterministic


def test_missing_word_feeds_back_then_succeeds():
    bad = json.loads(json.dumps(GOOD))
    bad["dialogue"][1]["zh"] = "我喜欢做饭。"
    sec = section([w("材料"), w("练习")], GR)
    llm = fake(bad, GOOD)
    res, warns = t.generate_dialogue(sec, sec.words, llm)
    assert len(llm.prompts) == 2 and "材料" in llm.prompts[1] and "previous attempt" in llm.prompts[1]
    assert warns == []


def test_last_attempt_accepts_one_missing_word_in_eight_with_warning():
    words = [w(x) for x in ["材料", "练习", "厨房", "唱歌", "做饭", "每天", "喜欢", "上海"]]
    sec = section(words, GR)
    res, warns = t.generate_dialogue(sec, words, fake(GOOD), attempts=2)
    assert "上海" in warns[0]  # only 1 of 8 missing, accepted


def test_too_many_missing_words_fails():
    words = [w(x) for x in ["材料", "练习", "苹果", "电脑"]]
    sec = section(words, GR)
    try:
        t.generate_dialogue(sec, words, fake(GOOD), attempts=2)
    except t.LessonTextError as e:
        assert "苹果" in str(e)
    else:
        raise AssertionError("should fail")


def test_questions_answered_by_the_opening_are_asked_again_but_never_a_warning():
    easy = json.loads(json.dumps(GOOD))
    easy["mcqs"][1] = {"q": "A问了什么？", "options": ["会做饭", "电影", "游泳", "跑步"], "answer": "A"}
    sec = section([w("材料")], GR)
    llm = fake(easy, GOOD)
    res, warnings = t.generate_dialogue(sec, sec.words, llm, attempts=3)
    assert res["mcqs"][1]["answer_text"] == "练习" and warnings == [] and t.TOO_EASY in llm.prompts[1]
    res, warnings = t.generate_dialogue(sec, sec.words, fake(easy, easy), attempts=2)
    assert res["mcqs"][1]["answer_text"] == "会做饭" and warnings == []
    assert "later turns" not in t.dialogue_prompt(sec, sec.words) and "who said" in t.dialogue_prompt(sec, sec.words)


def test_bad_mcq_is_hard_failure():
    bad = json.loads(json.dumps(GOOD))
    bad["mcqs"][0]["options"] = ["材料", "材料", "游泳", "跑步"]
    sec = section([w("材料")], GR)
    try:
        t.generate_dialogue(sec, sec.words, fake(bad), attempts=2)
    except t.LessonTextError as e:
        assert "mcq" in str(e)
    else:
        raise AssertionError("should fail")


def test_make_cloze_blanks_longest_first_without_overlap():
    words = [w("练习", "liànxí"), w("习", "xí"), w("材料", "cáiliào"), w("厨房", "chúfáng")]
    c = t.make_cloze("我每天练习，在厨房用材料做饭。", words)
    assert [b["answer"] for b in c["blanks"]] == ["练习", "厨房", "材料"]
    assert "____（liànxí）" in c["cloze"] and "练习" not in c["cloze"]
    assert c["cloze"].count("____") == 3


def test_make_cloze_caps_blanks():
    names = ["甲甲", "乙乙", "丙丙", "丁丁", "戊戊", "己己", "庚庚"]
    c = t.make_cloze("，".join(names), [w(n) for n in names], max_blanks=5)
    assert len(c["blanks"]) == 5 and c["blanks"][0]["answer"] == "甲甲" and c["blanks"][-1]["answer"] == "庚庚"


def test_section_targets_assigns_new_words_once_and_falls_back_to_review():
    s1 = section([w("甲甲"), w("乙乙")])
    s2 = a.Section(id="4A-L01-T2", lesson=1, text=2, text_type="dialogue", scene="s",
                   grammar=None, words=[w("乙乙"), w("旧词")])
    day = a.Day([s1, s2], [w("甲甲"), w("乙乙")], [w("旧词")], [])
    out = t.section_targets(day)
    assert [x["word"] for x in out[s1.id][0]] == ["甲甲", "乙乙"] and not out[s1.id][1]
    assert [x["word"] for x in out[s2.id][0]] == ["乙乙", "旧词"] and out[s2.id][1]  # review


def test_build_lesson_text_end_to_end_saves_and_reuses_cache():
    sec = section([w("材料"), w("练习"), w("厨房")], GR)
    day = a.Day([sec], sec.words, [], [])
    retell = {"retell": "他每天在厨房练习做饭，用新的材料做了很多好吃的菜，大家都说他做得很好吃，他也很高兴。"}
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "lessons" / "2026-12-18.json"
        a.save_cache(path, [sec.id], {"材料": {"pinyin": "cáiliào"}})
        llm = fake(GOOD, retell)
        res = t.build_lesson_text(day, path, "2026-12-18", llm, out=lambda *_: None)
        assert not res["failed"] and len(res["items"]) == 1 and res["retell"]["blanks"]
        data = json.loads(path.read_text(encoding="utf-8"))
        assert "材料" in data["cards"] and data["lesson_text"]["retell"]["cloze"]
        n = len(llm.prompts)
        t.build_lesson_text(day, path, "2026-12-18", llm, out=lambda *_: None)
        assert len(llm.prompts) == n  # all cached
        a.save_cache(path, [sec.id], {})  # saving cards keeps the reading texts
        assert "lesson_text" in json.loads(path.read_text(encoding="utf-8"))


def test_failure_is_reported_not_raised():
    sec = section([w("材料"), w("练习")], GR)
    day = a.Day([sec], sec.words, [], [])
    with tempfile.TemporaryDirectory() as d:
        res = t.build_lesson_text(day, Path(d) / "x.json", "2026-12-18", fake({"nope": 1}), out=lambda *_: None)
    assert sec.id in res["failed"] and res["items"] == [] and res["retell"] is None


if __name__ == "__main__":
    names = [n for n in list(globals()) if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} passed")
