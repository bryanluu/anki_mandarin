#!/usr/bin/env python3
"""Run Qwen's answer judge on a fixed set of answers and show how it rates them.

Use it after changing the judge prompt, or when a verdict in a lesson looked wrong. It needs
Ollama. "ok" means the verdict is one of the ratings a teacher would accept for that answer.

Usage: python scripts/study/check_judge.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils.ollama_client import require_ollama  # noqa: E402
from exercises import grade  # noqa: E402

DIALOGUE_1 = [{"speaker": "白家月", "zh": "照片是做什么用的？办学生证吗？", "en": "Photos for what? The student ID?"},
              {"speaker": "陈天中", "zh": "对，学生证要用照片。任何问题都可以来问我。", "en": "Right, the student ID needs photos. You can ask me any question."},
              {"speaker": "白家月", "zh": "好的。我什么时候可以搬进宿舍？", "en": "Okay. When can I move into the dorm?"}]
DIALOGUE_2 = [{"speaker": "陈天中", "zh": "别担心，要是你申请到奖学金，就能减轻不少压力。", "en": "Don't worry."},
              {"speaker": "白家月", "zh": "是啊，我打算这个周末把材料准备好。", "en": "Yes, I plan to prepare the materials this weekend."},
              {"speaker": "陈天中", "zh": "那太好了！需要帮忙就告诉我，我为你加油。", "en": "That's great! Tell me if you need help, I'll cheer for you."},
              {"speaker": "白家月", "zh": "谢谢！", "en": "Thanks!"}]


def translate(en, zh, word):
    return {"kind": "translate", "en": en, "zh": zh, "word": word}


def clean_fix(right, word):
    """A correction question whose sentence was already correct (the learner rewrote it anyway)."""
    return {"kind": "fix", "word": word, "right": right, "wrong": right, "clean": True, "why": ""}


def reply(lines, blank, en):
    return {"kind": "reply", "lines": lines, "blank": blank, "zh": lines[blank]["zh"], "en": en}


R = ("correct", "acceptable")
CASES = [
    # (item, learner answer, verdicts a teacher would accept)
    (translate("She got a scholarship to study in China.", "她拿到了去中国留学的奖学金。", "奖学金"),
     "她拿到一个在中国学习的奖学金", R),  # from a real run: 了 missing, 一个 not ideal, but clear
    (translate("She got a scholarship to study in China.", "她拿到了去中国留学的奖学金。", "奖学金"),
     "他拿到了去中国留学的奖学金。", ("wrong", "acceptable")),  # he instead of she
    (translate("I need materials.", "我需要材料。", "材料"), "我需要一些材料。", R),
    (translate("I need materials.", "我需要材料。", "材料"), "我需要材料吗。", ("wrong",)),
    (translate("He practises every day.", "他每天练习。", "练习"), "他每天都练习汉语。", R),
    (translate("He practises every day.", "他每天练习。", "练习"), "他练习每天。", ("wrong",)),
    (translate("The kitchen is big.", "厨房很大。", "厨房"), "厨房是大。", ("wrong", "acceptable")),
    (reply(DIALOGUE_1, 1, "Right, the student ID needs photos. You can ask me any question."),
     "是，入学证需要照片。任何问题你可以问我。", ("wrong", "acceptable")),  # from a real run: 入学证 is not the right word
    (reply(DIALOGUE_2, 2, "That's great! Tell me if you need help, I'll cheer for you."),
     "太好了！要是需要帮忙告诉我给你加油。", ("wrong", "acceptable")),  # from a real run: garbled
    (reply(DIALOGUE_2, 2, "That's great! Tell me if you need help, I'll cheer for you."),
     "太好了！需要帮忙的话就告诉我，我给你加油。", R),
    # Already-correct sentences the learner changed anyway (AM-167): from real runs, 2026-12-26 and 2026-12-28
    (clean_fix("我个人觉得这个办法比较好。", "个人"), "我个人觉得这个办法更好。", R),
    (clean_fix("我今天吃了一顿早餐，很饱。", "顿"), "我今天吃了一顿早餐，我很饱了。", R),
    (clean_fix("我个人觉得这个办法比较好。", "个人"), "我觉得个人这个办法比较好。", ("wrong",)),   # 个人 moved: breaks it
    # a wrong measure word is a slip, not an error (Bryan's real answer, 2026-12-27)
    (translate("This road is very wide.", "这条路很宽。", "宽"), "这个路很宽。", ("acceptable",)),
    (translate("I bought two books.", "我买了两本书。", "买"), "我买了两个书。", ("acceptable",)),
]


def main():
    require_ollama()
    good = 0
    for n, (item, answer, accepted) in enumerate(CASES, 1):
        g = grade(item, answer)
        verdict = g.get("verdict") or g["how"]
        ok = verdict in accepted
        good += ok
        judge = g["judge"] if isinstance(g["judge"], dict) else {}
        print(f"\n{'✅' if ok else '❌'} {n}. {item['kind']}: {answer}")
        print(f"   verdict: {verdict} (a teacher would say: {' or '.join(accepted)})")
        for key in ("reading", "reason", "better"):
            if judge.get(key):
                print(f"   {key}: {judge[key]}")
    print(f"\n{good}/{len(CASES)} verdicts as expected")


if __name__ == "__main__":
    main()
