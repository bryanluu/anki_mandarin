"""Offline tests for exercises.py with a fake LLM. Run: python tests/test_exercises.py"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
import ai_lesson as a  # noqa: E402
import exercises as e  # noqa: E402


def w(word, pinyin="x"):
    return {"word": word, "pinyin": pinyin, "pos": ["noun"], "english": "e"}


WORDS = [w("材料", "cáiliào"), w("练习", "liànxí"), w("厨房", "chúfáng"), w("食堂", "shítáng")]

FILL = {"items": [{"word": "材料", "zh": "我需要准备很多材料。", "en": "I need materials."},
                  {"word": "练习", "zh": "他每天都练习写汉字。", "en": "He practises."},
                  {"word": "厨房", "zh": "妈妈正在厨房做饭呢。", "en": "Mum cooks."}]}
REARR = {"items": [{"chunks": ["我", "每天", "在", "厨房", "练习"], "en": "I practise in the kitchen every day."},
                   {"chunks": ["他", "在", "食堂", "吃饭"], "en": "He eats in the canteen."}]}
TRANS = {"items": [{"en": "I need materials.", "zh": "我需要材料。", "word": "材料"},
                   {"en": "He practises daily.", "zh": "他每天练习。", "word": "练习"},
                   {"en": "The kitchen is big.", "zh": "厨房很大。", "word": "厨房"}]}
FIX = {"items": [{"wrong": "我在厨房做饭每天。", "right": "我每天在厨房做饭。", "en": "I cook in the kitchen every day.", "why": "Time comes before place.", "word": "厨房"}]}


def router(replies=None, judge=None):
    """Fake LLM answering by prompt content."""
    replies = replies or {}
    calls = []

    def llm(prompt):
        calls.append(prompt)
        if "grade a Mandarin" in prompt:
            if judge is None:
                raise ValueError("no judge")
            return judge
        if "different example sentences" in prompt:
            return fill_for(prompt)
        for key, val in (("natural Chinese sentences", "rearrange"), ("short English sentences", "translate"),
                         ("realistic learner mistake", "fix")):
            if key in prompt:
                return json.loads(json.dumps(replies.get(val, {})))
        return {}
    llm.calls = calls
    return llm


DEFAULT = {"fill": FILL, "rearrange": REARR, "translate": TRANS, "fix": FIX}


def test_squash_ignores_space_and_punctuation():
    assert e.squash("我 每天，在厨房。") == e.squash("我每天在厨房")
    assert e.squash("ＡＢ c!") == "abc"


def test_check_fill_rules():
    names = ["材料", "练习"]
    assert e.check_fill(FILL["items"][0], names)[0]["word"] == "材料"
    assert e.check_fill({"word": "苹果", "zh": "我吃苹果呢好吃。", "en": "x"}, names)[0] is None
    assert e.check_fill({"word": "练习", "zh": "练习练习再练习吧好不好", "en": "x"}, names)[0] is None  # three times
    assert e.check_fill({"word": "练习", "zh": "我们在练习，", "en": ""}, names)[0] is None


def test_check_rearrange_rules():
    names = ["厨房", "食堂"]
    assert e.check_rearrange(REARR["items"][0], names)[0]["zh"] == "我每天在厨房练习"
    assert e.check_rearrange({"chunks": ["我", "在", "厨房"], "en": "x"}, names)[0] is None  # too few
    assert e.check_rearrange({"chunks": ["我", "在", "厨房", "做饭。"], "en": "x"}, names)[0] is None  # punctuation
    assert e.check_rearrange({"chunks": ["我", "在", "家", "做饭"], "en": "x"}, names)[0] is None  # no target word


def test_check_fix_rules():
    names = ["厨房"]
    assert e.check_fix(FIX["items"][0], names)[0]["right"] == "我每天在厨房做饭。"
    bad = dict(FIX["items"][0], wrong="我每天在厨房做饭。")
    assert e.check_fix(bad, names)[0] is None  # same
    far = dict(FIX["items"][0], wrong="今天天气很好适合出去玩")
    assert e.check_fix(far, names)[0] is None  # too different


SENT = {"材料": "我需要准备很多材料。", "练习": "他每天都练习写汉字。", "厨房": "妈妈正在厨房做饭呢。", "食堂": "我们在学校食堂吃饭吧。"}


def fill_for(prompt, limit=None):
    listed = [wd for wd in SENT if f"- {wd} (" in prompt]
    return {"items": [{"word": wd, "zh": SENT[wd], "en": "x"} for wd in listed[:limit]]}


def test_generate_batch_retries_only_for_missing_items():
    calls = []

    def llm(prompt):
        calls.append(prompt)
        data = fill_for(prompt, limit=1 if len(calls) == 1 else None)
        if len(calls) == 1:
            data["items"].append({"word": "练习", "zh": "没有那个词", "en": "x"})
        return data
    items, warn = e.generate_batch("fill", WORDS, 3, llm, seed="s")
    assert len(items) == 3 and not warn and len(calls) == 2
    assert "previous attempt" in calls[1] and len({i["word"] for i in items}) == 3
    assert "Write 2 different" in calls[1]  # only the missing ones are asked for


def test_generate_batch_short_batch_warns_instead_of_raising():
    items, warn = e.generate_batch("fill", WORDS, 3, lambda p: {"items": []}, attempts=2)
    assert items == [] and "only 0 of 3 fill" in warn[0]


def test_parse_order():
    sh = ["在", "厨房", "我"]
    assert e.parse_order("3 1 2", sh) == "我在厨房"
    assert e.parse_order("312", sh) == "我在厨房"
    assert e.parse_order("3 1", sh) is None and e.parse_order("1 1 2", sh) is None
    assert e.parse_order("我在厨房", sh) == "我在厨房"


def test_cloze_explains_each_wrong_blank():
    item = {"kind": "cloze", "text": "李娜以前是一名护士，后来为了照顾家庭，她辞职了。",
            "blanks": [{"answer": "护士"}, {"answer": "家庭"}, {"answer": "辞职"}]}
    prompts = []

    def llm(prompt):
        prompts.append(prompt)
        return {"reasons": ["Li Na was a nurse.", "填 means to fill in."]}

    def boom(_):
        raise AssertionError("llm must not be called")

    g = e.grade(item, "医生 填 辞职", llm)
    assert not g["correct"] and g["how"] == "exact" and g["missed"] == ["护士", "家庭"]   # marked by exact match, as before
    assert g["reasons"] == [{"blank": 1, "yours": "医生", "answer": "护士", "reason": "Li Na was a nurse."},
                            {"blank": 2, "yours": "填", "answer": "家庭", "reason": "填 means to fill in."}]
    assert len(prompts) == 1 and item["text"] in prompts[0] and '"医生"' in prompts[0] and "辞职\"" not in prompts[0]
    assert e.result_data(item, "医生 填 辞职", g)["reasons"] == g["reasons"]
    assert e.grade(item, "护士 家庭 辞职", boom)["reasons"] == []                      # all right: no call
    g = e.grade(item, "医生", lambda p: {"reasons": ["Li Na was a nurse."]})         # blanks left empty: nothing to explain
    assert [r["blank"] for r in g["reasons"]] == [1] and g["missed"] == ["护士", "家庭", "辞职"]
    assert e.grade(item, "医生 填 辞职", lambda p: {"reasons": ["one only"]})["reasons"] == []   # wrong count: none
    assert e.grade(item, "医生 填 辞职", lambda p: {"reasons": ["ok", "说明"], "x": 1})["reasons"][1]["reason"] == "说明"
    assert e.grade(item, "医生 填 辞职", lambda p: "not json")["reasons"] == []


def test_shuffle_never_returns_the_original_order():
    chunks = ["我", "每天", "在", "厨房", "练习"]
    assert e.shuffle_chunks(chunks, "x") != chunks and sorted(e.shuffle_chunks(chunks, "x")) == sorted(chunks)


def test_grade_exact_paths_need_no_llm():
    def boom(_):
        raise AssertionError("llm must not be called")
    mcq = {"kind": "mcq", "answer": "C", "answer_text": "x", "options": ["a", "b", "x", "d"]}
    assert e.grade(mcq, " c ", boom)["correct"] and not e.grade(mcq, "A", boom)["correct"]
    cloze = {"kind": "cloze", "blanks": [{"answer": "材料"}, {"answer": "练习"}]}
    assert e.grade(cloze, "材料 练习", boom)["correct"]
    g = e.grade(cloze, "材料，错", boom)   # a wrong blank asks Qwen why; a failed call keeps the marking, without reasons
    assert not g["correct"] and g["missed"] == ["练习"] and g["reasons"] == []
    fill = dict(FILL["items"][0], kind="fill", pinyin="x")
    assert e.grade(fill, "材料", boom)["correct"]
    g = e.grade(fill, "练习", boom)
    assert not g["correct"] and g["missed"] == ["材料"]
    rr = dict(REARR["items"][0], kind="rearrange", zh="我每天在厨房练习", shuffled=["在", "我", "练习", "厨房", "每天"])
    assert e.grade(rr, "2 5 1 4 3", boom)["correct"]


def test_grade_judge_only_for_differing_freetext_and_it_is_logged():
    item = dict(TRANS["items"][0], kind="translate")
    judge = {"correct": True, "reason": "same meaning"}
    llm = router(judge=judge)
    g = e.grade(item, "我要准备材料。", llm)
    assert g["correct"] and g["how"] == "judge" and g["judge"] == judge and len(llm.calls) == 1
    g = e.grade(item, "我要准备东西。", router(judge=judge))  # required word missing: no judge
    assert not g["correct"] and g["how"] == "rule" and g["missed"] == ["材料"]
    g = e.grade(item, "我要准备材料。", router(judge=None))  # judge unavailable
    assert not g["correct"] and g["how"] == "judge_failed"
    g = e.grade(item, "我要准备材料。", router(judge={"correct": "yes"}))  # malformed verdict
    assert not g["correct"]


def text_result():
    turns = [{"speaker": "A", "zh": "你好，今天做什么？", "en": "Hi"},
             {"speaker": "B", "zh": "我要去厨房练习做饭。", "en": "I will practise cooking in the kitchen."},
             {"speaker": "A", "zh": "我也想准备一些材料。", "en": "I want materials too."},
             {"speaker": "B", "zh": "好，我们一起吧。", "en": "OK."}]
    mc = [{"q": "他们做什么？", "options": ["a", "b", "c", "d"], "answer": "B", "answer_text": "b"},
          {"q": "谁要材料？", "options": ["a", "b", "c", "d"], "answer": "A", "answer_text": "a"}]
    item = {"section": "4A-L01-T1", "scene": "s", "review": False, "targets": WORDS[:3],
            "target_words": ["材料", "练习", "厨房"], "extra_words": [], "warnings": [], "dialogue": turns, "mcqs": mc}
    retell = {"text": "t", "cloze": "他在____（chúfáng）练习。", "blanks": [{"answer": "厨房", "pinyin": "chúfáng"}], "section": "4A-L01-T1"}
    return {"items": [item], "retell": retell, "failed": {}}


def day():
    sec = a.Section(id="4A-L01-T1", lesson=1, text=1, text_type="dialogue", scene="s", grammar=None, words=WORDS)
    return a.Day([sec], WORDS, [], [])


def test_reply_items_hide_a_target_turn_and_are_distinct():
    items = e.reply_items(text_result(), 2, "d")
    assert len(items) == 2 and len({i["blank"] for i in items}) == 2 and all(i["blank"] >= 1 for i in items)
    assert all(i["words"] for i in items)
    lines, _ = e.prompt_lines(items[0])
    assert "____" in "".join(lines[:-1]) and items[0]["zh"] not in "".join(lines)


def test_build_exercises_order_counts_and_cache():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "lessons" / "x.json"
        llm = router(DEFAULT)
        res = e.build_exercises(day(), text_result(), path, "2026-12-18", llm, out=lambda *_: None)
        kinds = [i["kind"] for i in res["items"]]
        assert kinds == sorted(kinds, key=e.ORDER.index)
        assert {k: kinds.count(k) for k in e.ORDER} == {"mcq": 2, "cloze": 1, "fill": 1, "rearrange": 2, "reply": 0,
                                                       "translate": 3, "fix": 1}
        assert all(len(i["shuffled"]) == len(i["chunks"]) for i in res["items"] if i["kind"] == "rearrange")
        n = len(llm.calls)
        again = e.build_exercises(day(), text_result(), path, "2026-12-18", llm, out=lambda *_: None)
        assert len(llm.calls) == n and again["items"] == res["items"]
        a.save_cache(path, ["4A-L01-T1"], {})
        assert "exercises" in json.loads(path.read_text(encoding="utf-8"))


def test_build_exercises_without_dialogue_still_makes_sentence_items():
    with tempfile.TemporaryDirectory() as d:
        res = e.build_exercises(day(), None, Path(d) / "x.json", "2026-12-18", router(DEFAULT), out=lambda *_: None)
    assert {i["kind"] for i in res["items"]} == {"fill", "rearrange", "translate", "fix"}


def test_run_session_grades_logs_and_summarises():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "study_logs" / "x.json"
        res = e.build_exercises(day(), text_result(), Path(d) / "c.json", "2026-12-18", router(DEFAULT), out=lambda *_: None)
        items = res["items"]
        answers = []
        for it in items:
            if it["kind"] == "mcq":
                answers.append(it["answer"])
            elif it["kind"] == "cloze":
                answers.append("厨房")
            elif it["kind"] == "fill":
                answers.append(it["word"] if len(answers) % 2 else "错")
            elif it["kind"] == "rearrange":
                answers.append(" ".join(str(it["shuffled"].index(c) + 1) for c in it["chunks"]) if len(set(it["chunks"])) == len(it["chunks"]) else "")
            elif it["kind"] == "reply":
                answers.append(it["zh"])
            elif it["kind"] == "translate":
                answers.append(f"我要准备{it['word']}。")
            else:
                answers.append("")  # skipped
        feed = iter(answers)
        shown = []
        run = e.run_session(res, path, "2026-12-18", router(judge={"correct": True, "reason": "ok"}),
                            inp=lambda p: next(feed), out=shown.append)
        assert run["finished"] and len(run["items"]) == len(items)
        assert [i["shown"] for i in run["items"]] == [[n, len(items)] for n in range(1, len(items) + 1)]   # the tutor's numbers
        text = "\n".join(map(str, shown))
        assert "accepted as an alternative" in text and "Result:" in text and "Answer:" in text
        saved = json.loads(path.read_text(encoding="utf-8"))
        assert saved["date"] == "2026-12-18" and len(saved["runs"]) == 1
        tr = [i for i in saved["runs"][0]["items"] if i["kind"] == "translate"][0]
        assert tr["how"] == "judge" and tr["judge"]["reason"] == "ok" and tr["correct"]
        skipped = [i for i in saved["runs"][0]["items"] if i["how"] == "skipped"]
        assert skipped and skipped[0]["kind"] == "fix" and not skipped[0]["correct"]


def test_run_session_quit_and_invalid_rearrange_retry():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "log.json"
        res = {"items": [{"kind": "rearrange", "chunks": ["我", "在", "家"], "shuffled": ["在", "家", "我"], "zh": "我在家",
                          "en": "I am home"},
                         {"kind": "fill", "word": "材料", "zh": "材料", "en": "x", "pinyin": "p"}], "warnings": []}
        feed = iter(["9 9", "3 1 2", ":q"])
        run = e.run_session(res, path, "d", router(), inp=lambda p: next(feed), out=lambda *_: None)
        assert not run["finished"] and len(run["items"]) == 1 and run["items"][0]["correct"]
        assert json.loads(path.read_text(encoding="utf-8"))["runs"][0]["finished"] is False


def test_a_translation_without_its_word_or_in_no_chinese_is_asked_again():
    """Leaving out the practised word is a slip of reading, not of Chinese: it isn't marked wrong."""
    item = {"kind": "translate", "word": "材料", "zh": "我需要材料。", "en": "I need materials."}
    prompts, shown = [], []
    feed = iter(["I need it", "我需要东西。", "我需要材料。"])
    with tempfile.TemporaryDirectory() as d:
        run = e.new_run()
        assert e.ask_items([item], run, Path(d) / "l.json", "d", None, lambda p="": prompts.append(p) or next(feed), shown.append)
    assert [getattr(p, "data", None) for p in prompts] == [
        None, {"retry": "Answer in Chinese", "word": "材料"}, {"retry": "Your sentence doesn't use 材料 yet: add it", "word": "材料"}]
    assert "Enter to skip" in prompts[2] and run["items"][0]["correct"] and run["items"][0]["response"] == "我需要材料。"
    assert e.needs_more(item, "") is None and e.needs_more(item, ":q") is None and e.needs_more(item, "?材料") is None
    assert e.needs_more({**item, "kind": "reply"}, "我需要东西。") is None and e.needs_more({**item, "kind": "fix"}, "ok") is None


def test_a_wrong_cloze_prints_a_line_per_reason():
    item = {"kind": "cloze", "text": "李娜以前是一名护士，后来为了照顾家庭，她辞职了。",
            "cloze": "李娜以前是一名____（hù shi），后来为了照顾____（jiā tíng），她辞职了。",
            "blanks": [{"answer": "护士", "pinyin": "hù shi"}, {"answer": "家庭", "pinyin": "jiā tíng"}]}
    shown = []
    with tempfile.TemporaryDirectory() as d:
        run = e.new_run()
        e.ask_items([item], run, Path(d) / "l.json", "d", lambda p: {"reasons": ["Li Na was a nurse.", "填 means to fill in."]},
                    lambda p="": "医生 填", shown.append)
    said = [str(x) for x in shown]
    assert "   🧐 医生 → 护士: Li Na was a nurse." in said and "   🧐 填 → 家庭: 填 means to fill in." in said
    assert len(run["items"][0]["reasons"]) == 2   # kept in the log


def test_a_correction_must_keep_its_word_when_the_sentence_shows_it():
    fix = {"kind": "fix", "word": "厨房", "wrong": "我在厨房做饭每天。", "right": "我每天在厨房做饭。", "en": "e", "why": "w"}
    assert e.required_word(fix) == "厨房" and e.needs_more(fix, "我每天做饭。") == "Your sentence doesn't use 厨房 yet: add it"
    assert e.needs_more(fix, "我每天在厨房做饭。") is None and e.needs_more(fix, "对") is None
    hidden = {**fix, "wrong": "我每天在做饭。"}           # the mistake is the missing word: don't give it away
    assert e.required_word(hidden) is None and e.needs_more(hidden, "我每天做饭。") is None
    assert e.question_data(fix, 1, 1)["word"] == "厨房" and e.question_data(hidden, 1, 1)["word"] == ""


def test_a_wrong_measure_word_is_named_in_the_result():
    assert e.measure_slip("这个路很宽。", "这条路很宽。") == "条" and e.measure_slip("这路很宽。", "这条路很宽。") == ""
    assert e.measure_slip("我买了两本书。", "我买了两本书。") == "" and e.measure_slip("他很大。", "他很高。") == ""
    item = {"kind": "translate", "word": "宽", "zh": "这条路很宽。", "en": "e"}
    graded = {"correct": True, "verdict": "acceptable", "how": "judge", "expected": "这条路很宽。",
              "judge": {"reason": "条 for roads", "better": ""}}
    assert e.result_data(item, "这个路很宽。", graded)["measure"] == "条"


def test_questions_and_results_carry_their_data():
    items = [{"kind": "rearrange", "chunks": ["我", "在", "家"], "shuffled": ["在", "家", "我"], "zh": "我在家", "en": "I am home"},
             {"kind": "fill", "word": "材料", "zh": "我要材料。", "en": "I need it", "pinyin": "cáiliào", "bag": ["材料", "厨房"]},
             {"kind": "translate", "word": "材料", "zh": "我需要材料。", "en": "I need materials.", "section": "4A-L01-T1"},
             {"kind": "fix", "word": "厨房", "wrong": "我在厨房做饭每天。", "right": "我每天在厨房做饭。", "why": "Time first."}]
    feed = iter(["3 1 2", "", "我要材料。", "我在厨房每天做饭。"])
    judge = {"reading": "", "verdict": "wrong", "reason": "Word order.", "better": "我每天在厨房做饭。"}
    shown = []
    with tempfile.TemporaryDirectory() as d:
        e.ask_items(items, e.new_run(), Path(d) / "l.json", "d", lambda p: dict(judge), lambda p="": next(feed), shown.append)
    data = [p.data for p in shown if getattr(p, "data", None)]
    questions, results = [d["question"] for d in data if "question" in d], [d["result"] for d in data if "result" in d]
    assert [q["kind"] for q in questions] == ["rearrange", "fill", "translate", "fix"] and questions[0]["pieces"] == ["在", "家", "我"]
    assert questions[1]["parts"] == ["我要", "。"] and questions[1]["pinyin"] == ["cáiliào"] and questions[1]["bag"] == ["材料", "厨房"]
    assert questions[2]["word"] == "材料" and "zh" not in questions[2] and questions[3]["sentence"] == "我在厨房做饭每天。"
    assert questions[2]["text"] == "4A-L01-T1" and "section" not in questions[2]   # the screen says which section
    assert results[0] == {**results[0], "verdict": "good", "yours": "我在家", "answer": "我在家"}
    assert results[1]["verdict"] == "skipped" and results[1]["answer"] == "材料"
    assert results[2]["verdict"] == "bad" and results[2]["reason"] == "Word order." and results[2]["better"] == "我每天在厨房做饭。"
    assert results[3]["verdict"] == "bad" and results[3]["better"] == "" and results[3]["why"] == "Time first."   # same as the answer


def test_run_session_keyboard_interrupt_saves_progress():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "log.json"
        res = {"items": [{"kind": "mcq", "q": "q", "options": list("abcd"), "answer": "A", "answer_text": "a"}] * 2, "warnings": []}
        calls = iter(["A"])

        def inp(p):
            try:
                return next(calls)
            except StopIteration:
                raise KeyboardInterrupt
        run = e.run_session(res, path, "d", router(), inp=inp, out=lambda *_: None)
        assert len(run["items"]) == 1 and not run["finished"] and path.exists()


def test_show_exercises_prints_answers_and_show_reading_can_hide_them():
    import contextlib
    import io
    import lesson_text as t
    with tempfile.TemporaryDirectory() as d:
        res = e.build_exercises(day(), text_result(), Path(d) / "x.json", "2026-12-18", router(DEFAULT), out=lambda *_: None)
    lines = []
    e.show_exercises(res, out=lines.append)
    text = "\n".join(lines)
    assert text.count("answer:") == len(res["items"]) and "Time comes before place." in text
    for answers in (True, False):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            t.show_reading(text_result(), answers=answers)
        out = buf.getvalue()
        assert "好，我们一起吧" in out  # the dialogue is always shown
        assert ("answer:" in out) == answers and ("Retell cloze" in out) == answers and ("Q1." in out) == answers


def test_a_fix_item_needs_its_meaning():
    names = {"厨房"}
    item = {k: v for k, v in FIX["items"][0].items() if k != "en"}
    found, problem = e.check_fix(item, names)
    assert found is None and "en must be present" in problem

if __name__ == "__main__":
    names = [n for n in list(globals()) if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} passed")
