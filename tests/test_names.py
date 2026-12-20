"""Offline tests for the grey proper nouns. Run: python tests/test_names.py"""
import json
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import exercises as e  # noqa: E402
import lookup as lk  # noqa: E402
import names as n  # noqa: E402
import test_tui as tt  # noqa: E402

DATA = Path(__file__).resolve().parents[1] / "data" / "reference" / "hsk4_lessons_enriched.json"


def found(text):
    return n.pattern().findall(text)


def test_finds_names_and_places():
    assert found("白家月想租房，李文陪白家月去看房。") == ["白家月", "李文", "白家月"]
    assert found("她去北京见王老师和家月。") == ["北京", "王", "家月"]
    assert found("小李，你好！天中呢？") == ["小李", "天中"]


def test_leaves_ordinary_words_alone():
    for text in ("今天中午吃什么？", "我的行李文件在这儿。", "明天中国", "房东和老师", "老张开了", "外面下小雨了", "学校旁边有个小林子", "周围很安静，恐怕不热闹"):
        assert found(text) in ([], ["中国"]), (text, found(text))


def test_no_study_word_is_a_name_and_every_scene_name_is_known():
    lessons = json.loads(DATA.read_text(encoding="utf-8"))
    sections = [s for lesson in lessons for s in lesson["sections"]]
    words = [w["word"] for s in sections for w in s["words"] if w["pos"]]
    assert [w for w in words if found(w)] == []
    cast = "白家月|陈天中|李文|刘明|王一雪|王一飞|安妮|杨同乐|刘小雪"
    for scene in (s.get("scene") or "" for s in sections):
        assert re.findall(cast, scene) == [x for x in found(scene) if re.fullmatch(cast, x)]


def test_looked_up_names_are_remembered_also_from_the_logs():
    assert not found("赵小云来了") and n.add("赵小云", "Zhào Xiǎoyún") and not n.add("赵小云", "Zhào Xiǎoyún")
    assert found("赵小云来了") == ["赵小云"]
    assert not n.add("周围", "zhōuwéi") and not found("周围")
    with tempfile.TemporaryDirectory() as d:
        Path(d, "a.json").write_text(json.dumps({"runs": [{"lookups": [{"word": "丽江", "pinyin": "Lìjiāng"}, {"word": "挺", "pinyin": "tǐng"}]}, {}]}))
        Path(d, "b.json").write_text("{broken")
        n.load(d)
    assert found("丽江挺远") == ["丽江"]


def test_qwen_lists_the_names_it_wrote():
    asked = []

    def llm(prompt, retries=2):
        asked.append((prompt, retries))
        return {"items": [{"zh": "周海明和高经理在丽水的房东那儿。"}],
                "names": {"周海明": "Zhōu Hǎimíng", "高经理": "Gāo jīnglǐ", "丽水": "Líshuǐ", "房东": "Fángdōng", "马小红": "Mǎ Xiǎohóng", "那儿": "nàr"}}
    with tempfile.TemporaryDirectory() as d:
        path = Path(d, "sub", "names.json")
        ask = n.asking(llm, path, ["房东"])
        reply = ask("Write.", retries=1)
        assert list(reply) == ["items"] and asked == [("Write." + n.REQUEST, 1)] and ask.plain is llm
        # not: a surname alone, a study word, a name that is not in the text, a word without a capital
        assert json.loads(path.read_text(encoding="utf-8")) == {"周海明": "Zhōu Hǎimíng", "丽水": "Líshuǐ"}
        assert found("周海明在丽水找房东") == ["周海明", "丽水"]
        n._looked_up.clear()
        n._pattern = None
        assert not found("周海明")
        n.load(d, path)  # the next day
        assert found("周海明") == ["周海明"]


def test_odd_replies_do_no_harm():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d, "names.json")
        for reply in ([1], {"a": "好"}, {"names": ["赵云"]}, {"a": "赵云", "names": {"赵云": None}}, {"names": None}):
            assert n.asking(lambda p: reply, path)("x") == reply and not path.exists()
        path.write_text("{broken")
        n.load(d, path)


def test_the_check_of_a_correction_is_not_asked_for_names():
    prompts = []
    ask = n.asking(lambda p: prompts.append(p) or {}, "unused")
    e.verify_fix({"wrong": "a", "right": "b"}, ask)
    assert len(prompts) == 1 and n.REQUEST not in prompts[0]


def test_a_lookup_adds_the_name_at_once():
    lookup = lk.Lookup(lambda *a, **k: None, out=lambda *_: None)
    before = tt.looks("   孙大明很高。")
    lookup.record("孙大明", "new", "Sūn Dàmíng", "a person's name", None, "孙大明")
    assert "name" not in before and tt.looks("   孙大明很高。")["name"] == "孙大明"


def test_colours():
    assert tt.looks("   我和李文去图书馆。") == {"": "   我和去图书馆。", "name": "李文"}
    assert tt.looks("   ❌ Answer: 李文很忙。") == {"bad": "   ❌ Answer: ", "name": "李文", "right": "很忙。"}
    said = tt.looks("   白家月：李文，你好")  # who speaks keeps its colour, who is mentioned is grey
    assert said["name"] == "李文" and any(k.startswith("who") and v == "白家月：" for k, v in said.items())


if __name__ == "__main__":
    tests = [t for t in list(globals()) if t.startswith("test_")]
    for t in tests:
        globals()[t]()
    print(f"{len(tests)} passed")
