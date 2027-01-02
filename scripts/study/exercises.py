"""Exercises, grading and the interactive session for the daily lesson (step 4 of 6).

Qwen writes the sentences, code checks them and builds the questions (blanks, shuffles) so that
answers can be graded by exact match. Only when an answer differs from the key does Qwen judge
whether it is an acceptable alternative, and the full verdict is logged.

Kinds: mcq, cloze (from lesson_text), fill, rearrange, reply, translate, fix.
"""
import difflib
import json
import random
import re
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils.ollama_client import generate_json  # noqa: E402
from lesson_text import _load, _save, write_json  # noqa: E402
from prompts import STOP, Prompt, indent  # noqa: E402

CJK = re.compile(r"[\u4e00-\u9fff]")
STRIP = re.compile(r"[\s\u3000-\u303f!-/:-@\[-`{-~]")
COUNTS = {"fill": 1, "rearrange": 2, "reply": 0, "translate": 3, "fix": 1}
PROMPT_VERSION = 4  # bump when prompts change, so cached exercises are rebuilt
ORDER = ["mcq", "cloze", "fill", "rearrange", "reply", "translate", "fix"]
TITLES = {"mcq": "Comprehension", "cloze": "Retell cloze", "fill": "Fill in the blank",
          "rearrange": "Rearrange the sentence", "reply": "Complete the dialogue",
          "translate": "Translate into Chinese", "fix": "Correct the sentence"}


def squash(text):
    """Comparison key for answers: NFKC, no spaces or punctuation, lower case."""
    return STRIP.sub("", unicodedata.normalize("NFKC", str(text))).lower()


# ------------------------------------------------------------------ generation

def _words_lines(words):
    return "\n".join(f"- {w['word']} ({w['pinyin']}): {w.get('english', '')}" for w in words)


def _tail(feedback):
    return ("\n\nYour previous attempt had these problems, fix them:\n- " + "\n- ".join(feedback)) if feedback else ""


def fill_prompt(words, count, feedback=None):
    return f"""You write exercises for an HSK 4 Mandarin learner.
Write {count} different example sentences, one for each of these words:
{_words_lines(words)}

Reply with ONLY a JSON object: {{"items": [{{"word": "...", "zh": "...", "en": "..."}}]}}
Rules: "zh" is one natural sentence of 8 to 25 characters that contains the word exactly as written, exactly once, with context that makes its meaning clear. Use simple HSK 3-4 vocabulary otherwise. "en" is the English translation.{_tail(feedback)}"""


def rearrange_prompt(words, count, feedback=None):
    return f"""You write exercises for an HSK 4 Mandarin learner.
Write {count} natural Chinese sentences, each using one of these words:
{_words_lines(words)}

Reply with ONLY a JSON object: {{"items": [{{"chunks": ["...", "..."], "en": "..."}}]}}
Rules: each sentence is ONE simple clause in the plain order subject, time, place, verb, object, so that only one word order sounds natural (for example 我 / 明天 / 在家 / 看 / 电影). Do not write two clauses or exclamations. "chunks" is the sentence split into 4 to 7 pieces, in the correct order, each piece a word or short phrase of 1 to 6 characters, with no punctuation. It is at most 20 characters in total. Use simple HSK 3-4 vocabulary otherwise. "en" is the English translation.{_tail(feedback)}"""


def translate_prompt(words, count, feedback=None):
    return f"""You write exercises for an HSK 4 Mandarin learner.
Write {count} short English sentences for the learner to translate into Chinese, each needing one of these words:
{_words_lines(words)}

Reply with ONLY a JSON object: {{"items": [{{"en": "...", "zh": "...", "word": "..."}}]}}
Rules: "zh" is the natural reference translation, at most 25 characters, using the word exactly as written. "word" is that word. Use simple HSK 3-4 vocabulary otherwise.{_tail(feedback)}"""


def fix_prompt(words, count, feedback=None):
    return f"""You write exercises for an HSK 4 Mandarin learner.
Write {count} pairs of a Chinese sentence with one realistic learner mistake and its correction, each using one of these words:
{_words_lines(words)}

Reply with ONLY a JSON object: {{"items": [{{"wrong": "...", "right": "...", "en": "...", "why": "...", "word": "..."}}]}}
Rules: "en" is the English meaning of "right", so the learner knows which way to correct it. The mistake is a single wrong word order, a wrong or missing word, or a wrong measure word. "right" is a natural sentence of at most 25 characters that contains the word exactly as written, and "wrong" differs from it only by that one mistake. "why" is one short English sentence explaining the fix. Both sentences must be things a native speaker could say in daily life, so avoid fixed expressions and interjections.{_tail(feedback)}"""


def check_fill(raw, names):
    zh, en, word = (str(raw.get(k, "")).strip() for k in ("zh", "en", "word"))
    if word not in names:
        return None, f"the word '{word}' is not one of the given words"
    if zh.count(word) != 1:
        return None, f"the sentence for {word} must contain it exactly once"
    if not CJK.search(zh) or not 6 <= len(zh) <= 35 or not en:
        return None, f"the sentence for {word} is the wrong length or has no English"
    return {"kind": "fill", "word": word, "zh": zh, "en": en}, None


def check_rearrange(raw, names):
    chunks = raw.get("chunks")
    if not isinstance(chunks, list) or not 4 <= len(chunks) <= 7:
        return None, "chunks must be a list of 4 to 7 pieces"
    chunks = [str(c).strip() for c in chunks]
    sentence = "".join(chunks)
    if any(not c or len(c) > 8 or squash(c) != c.lower() or not CJK.search(c) for c in chunks):
        return None, "each chunk must be 1 to 6 Chinese characters with no punctuation or spaces"
    if len(sentence) > 24 or not any(n in sentence for n in names):
        return None, "the sentence must be short and use one of the given words"
    if not str(raw.get("en", "")).strip():
        return None, "missing English translation"
    return {"kind": "rearrange", "chunks": chunks, "zh": sentence, "en": str(raw["en"]).strip()}, None


def check_translate(raw, names):
    zh, en, word = (str(raw.get(k, "")).strip() for k in ("zh", "en", "word"))
    if word not in names or word not in zh:
        return None, "word must be one of the given words and appear in zh"
    if not CJK.search(zh) or len(zh) > 30 or not en:
        return None, "zh must be Chinese of at most 25 characters and en must be present"
    return {"kind": "translate", "word": word, "zh": zh, "en": en}, None


def check_fix(raw, names):
    wrong, right, why, word, en = (str(raw.get(k, "")).strip() for k in ("wrong", "right", "why", "word", "en"))
    if word not in names or word not in right:
        return None, "word must be one of the given words and appear in 'right'"
    if not CJK.search(wrong) or not CJK.search(right) or len(right) > 30 or not why or not en:
        return None, "wrong and right must be Chinese sentences, and why and en must be present"
    if squash(wrong) == squash(right):
        return None, "'wrong' must differ from 'right'"
    if difflib.SequenceMatcher(None, squash(wrong), squash(right)).ratio() < 0.6:
        return None, "'wrong' must differ from 'right' by only one small mistake"
    return {"kind": "fix", "word": word, "wrong": wrong, "right": right, "en": en, "why": why}, None


GENERATORS = {"fill": (fill_prompt, check_fill), "rearrange": (rearrange_prompt, check_rearrange),
              "translate": (translate_prompt, check_translate), "fix": (fix_prompt, check_fix)}


def pick_words(pool, count, rnd):
    pool = list(pool)
    rnd.shuffle(pool)
    out = pool[:count]
    while pool and len(out) < count:  # fewer words than items: cycle
        out.append(pool[len(out) % len(pool)])
    return out


def generate_batch(kind, pool, need, llm=generate_json, attempts=3, seed=""):
    """Up to `need` valid items of one kind. Only the missing items are asked for again. A short
    batch comes back with a warning, it is never an error."""
    prompt_fn, check = GENERATORS[kind]
    rnd = random.Random(f"{seed}-{kind}")
    pool = [w for w in pool if len(w["word"]) >= 2] or pool  # single characters hide inside compounds
    names = [w["word"] for w in pool]
    items, used, feedback = [], set(), None
    for _ in range(attempts):
        missing = need - len(items)
        if missing <= 0:
            break
        free = [w for w in pool if w["word"] not in used] or pool
        words = pick_words(free, missing if kind == "fill" else min(len(pool), 6), rnd)
        words = list({w["word"]: w for w in words}.values())
        try:
            data = llm(prompt_fn(words, missing, feedback))
        except ValueError as e:
            feedback = [str(e)]
            continue
        raw_items = data.get("items") if isinstance(data, dict) else None
        feedback = [] if isinstance(raw_items, list) else ["reply must be a JSON object with an items list"]
        for raw in raw_items if isinstance(raw_items, list) else []:
            item, problem = check(raw, [w["word"] for w in words]) if isinstance(raw, dict) else (None, "item must be an object")
            if problem:
                feedback.append(problem)
            elif (item.get("zh") or item.get("right")) in {i.get("zh") or i.get("right") for i in items}:
                feedback.append("sentences must be different")
            elif kind == "fix" and not verify_fix(item, llm):
                feedback.append(f"'{item['right']}' is not a natural sentence, or '{item['wrong']}' is not clearly wrong")
            elif kind == "fill" and item["word"] in used:
                feedback.append(f"{item['word']} already has a sentence")
            elif len(items) < need:
                items.append(item)
                used.add(item.get("word", ""))
    warnings = [] if len(items) >= need else [f"only {len(items)} of {need} {kind} items could be generated"]
    return items, warnings


def verify_fix(item, llm):
    """A second look at an error-correction item. Only an explicit no rejects it."""
    llm = getattr(llm, "plain", llm)  # no names to ask for here
    try:
        data = llm(f"""You check Mandarin exercises.
Sentence A: {item['wrong']}
Sentence B: {item['right']}
Is B a natural, correct sentence a native speaker would say, and is A clearly wrong because of a mistake?
Reply with ONLY a JSON object: {{"b_natural": true, "a_wrong": true}} (each true or false)""")
    except ValueError:
        return True
    return not (isinstance(data, dict) and (data.get("b_natural") is False or data.get("a_wrong") is False))


def shuffle_chunks(chunks, seed):
    rnd = random.Random(seed)
    order = list(chunks)
    for _ in range(20):
        rnd.shuffle(order)
        if order != chunks:
            break
    return order


def reply_items(text_result, count, seed):
    """Complete-the-dialogue items made in code: one turn of a dialogue is hidden."""
    rnd = random.Random(f"{seed}-reply")
    pools = []
    for it in (text_result or {}).get("items", []):
        names = [w["word"] for w in it["targets"]]
        turns = [i for i, t in enumerate(it["dialogue"]) if i >= 1 and len(t["zh"]) >= 6]
        good = [i for i in turns if any(n in it["dialogue"][i]["zh"] for n in names)] or turns
        rnd.shuffle(good)
        pools.append((it, good))
    out = []
    while len(out) < count and any(g for _, g in pools):
        for it, good in pools:
            if good and len(out) < count:
                i = good.pop()
                turn = it["dialogue"][i]
                out.append({"kind": "reply", "section": it["section"], "lines": it["dialogue"], "blank": i,
                            "zh": turn["zh"], "en": turn["en"],
                            "words": [n for n in (w["word"] for w in it["targets"]) if n in turn["zh"]]})
    return out


CLEAN_SHARE = 0.34  # about one correction question in three shows a sentence that is already correct
NO_CHANGE = {"ok", "okay", "correct", "fine", "none", "no", "nothing", "-", "0", "对", "没错", "没问题", "没有错"}


def with_clean(items, date):
    """Mark some correct-the-sentence items as already correct (decided by the date, so a rerun
    shows the same ones). The sentence shown is then the 'right' one."""
    for n, item in enumerate(i for i in items if i["kind"] == "fix"):
        item["clean"] = random.Random(f"{date}-fix-clean-{n}").random() < CLEAN_SHARE
    return items


def claims_no_mistake(response):
    return squash(response) in {squash(x) for x in NO_CHANGE}  # Enter is always "skip", so it is not here


def shown_sentence(item):
    """The sentence a correction question shows: the clean one, or the one with the mistake."""
    return item["right"] if item.get("clean") else item["wrong"]


def text_items(text_result):
    """The items that come with the readings: comprehension questions and the retell cloze."""
    items, texts = [], (text_result or {}).get("items", [])
    for it in texts:
        per = 2 if len(texts) == 1 else 1  # keep two-text days short
        items += [{"kind": "mcq", "section": it["section"], "n": n, **m} for n, m in enumerate(it["mcqs"][:per], 1)]
    if (text_result or {}).get("retell"):
        items.append({"kind": "cloze", **text_result["retell"]})
    return items


def build_exercises(day, text_result, cache_path, date, llm=generate_json, regenerate=False, out=print):
    """All exercises for the day, cached in the day's file. Returns {"items": [...], "warnings": [...]}."""
    pool = [w for w in day.new_words if w["pos"]] or [w for w in day.known_words if w["pos"]]
    key = [w["word"] for w in pool]
    cached = {} if regenerate else _load(cache_path).get("exercises", {})
    stamp = {"counts": COUNTS, "version": PROMPT_VERSION, "dialogue": bool(text_result)}
    if cached.get("words") == key and cached.get("stamp") == stamp and cached.get("items"):
        out("exercises (cached)")
        return {"items": with_clean(cached["items"], date), "warnings": cached.get("warnings", [])}
    items, warnings = text_items(text_result), []
    if text_result:
        items += reply_items(text_result, COUNTS["reply"], f"{date}")
    for kind in ("fill", "rearrange", "translate", "fix"):
        if not pool or not COUNTS[kind]:
            continue
        out(f"{kind} ...")
        got, warn = generate_batch(kind, pool, COUNTS[kind], llm, seed=date)
        if kind == "rearrange":
            for n, g in enumerate(got):
                g["shuffled"] = shuffle_chunks(g["chunks"], f"{date}-rearrange-{n}")
        if kind == "fill":
            by = {w["word"]: w for w in pool}
            for g in got:
                g["pinyin"] = by[g["word"]]["pinyin"]
        items += got
        warnings += warn
    items.sort(key=lambda i: ORDER.index(i["kind"]))
    _save(cache_path, "exercises", {"words": key, "stamp": stamp, "items": items, "warnings": warnings})
    return {"items": with_clean(items, date), "warnings": warnings}


# --------------------------------------------------------------- presentation

HINT_KINDS = ("fill", "cloze")  # a bare ? shows or hides the pinyin of their blanks
BLANK_PINYIN = re.compile(r"____（[^）]*）")


def blank_sentence(item, pinyin=False):
    return item["zh"].replace(item["word"], f"____（{item['pinyin']}）" if pinyin else "____", 1)


def blank_cloze(item, pinyin=False):
    """The retell with its blanks. It is stored with the pinyin, which is removed here unless asked for."""
    if pinyin:
        return item["cloze"]
    return BLANK_PINYIN.sub("____", item["cloze"]).replace("________", "____ ____")  # keep neighbours apart


BAG_KINDS = ("fill", "cloze", "translate")  # an answer without the target word is wrong, so show the choices
BAG_EXTRA = {"fill": 4, "cloze": 3, "translate": 4}  # other words in the bag besides the answers


def word_bag(item, lesson_words=None, day_words=()):
    """The words to choose from: the answers plus others from the same text, then from today's words,
    that are not in the question already. The order is always the same for the same item."""
    answers = list(dict.fromkeys(item_words(item)))
    rnd = random.Random(f"bag-{item['kind']}-{expected_text(item)}")
    lesson_words = lesson_words or {}
    texts = {lesson_words[w].get("section") for w in answers if w in lesson_words} - {None}
    near = [w for w, info in lesson_words.items() if info.get("section") in texts and info.get("pos")]
    sentence = item.get("text") or item["zh"]
    others = []
    for group in (near, [w for w in day_words if w not in near]):
        group = [w for w in group if w not in answers and w not in sentence]
        rnd.shuffle(group)
        others += group
    bag = answers + others[:BAG_EXTRA[item["kind"]]]
    rnd.shuffle(bag)
    return bag


def with_bags(items, lesson_words=None, day_words=()):
    """The items to ask, with a word bag where one helps. Cached and earlier items get theirs here too."""
    return [{**i, "bag": word_bag(i, lesson_words, day_words)} if i["kind"] in BAG_KINDS else i for i in items]


def bag_line(item):
    """A bag holding only the answer would give it away, so then there is none."""
    bag = item.get("bag") or []
    return [f"🎒 {' · '.join(bag)}"] if len(bag) > 1 else []


def prompt_lines(item, pinyin=False):
    """(lines to show, what to type). The pinyin of the blanks is only there when `pinyin` is set."""
    k = item["kind"]

    def with_toggle(hint):
        return Prompt(f"{hint} (? {'hides' if pinyin else 'shows'} the pinyin)", hint)
    if k == "mcq":
        lines = [item["q"]] + [f"  {l}. {o}" for l, o in zip("ABCD", item["options"])]
        return lines, "Letter (A-D)"
    if k == "cloze":
        return [blank_cloze(item, pinyin), *bag_line(item)], with_toggle(f"{len(item['blanks'])} words, in order, separated by spaces")
    if k == "fill":
        return [blank_sentence(item, pinyin), f"({item['en']})", *bag_line(item)], with_toggle("The missing word")
    if k == "rearrange":
        return [f"  {n}. {c}" for n, c in enumerate(item["shuffled"], 1)] + [f"({item['en']})"], \
            "The numbers in order, e.g. 3 1 2 4 (or type the sentence)"
    if k == "reply":
        lines = [f"{t['speaker']}：{'____' if i == item['blank'] else t['zh']}" for i, t in enumerate(item["lines"])]
        return lines + [f"Missing line, in English: {item['en']}"], "The missing line in Chinese"
    if k == "translate":
        bag = bag_line(item)
        return [item["en"], *bag], f"Chinese sentence, using {item['word']}" if item.get("word") else "Chinese sentence"
    shown = shown_sentence(item)
    meaning = [f"({item['en']})"] if item.get("en") else []
    return [shown, *meaning, Prompt("(it may have one mistake: rewrite the whole sentence correctly, or type ok if it is already correct)",
                          "(it may have one mistake)")], \
        Prompt("The corrected sentence, or ok if nothing needs fixing", "The corrected sentence")


def item_actions(item, pinyin=False, lookup=True):
    """What can be typed at this question besides the answer, for the app's bottom bar."""
    actions = [("Enter", "skip")]
    if item["kind"] in HINT_KINDS:
        actions.append(("?", "hide pinyin" if pinyin else "show pinyin"))
    if item["kind"] == "fix":
        actions.append(("ok", "already correct"))
    if lookup:
        actions.append(("word" if item["kind"] == "mcq" else "?word", "look up"))
    return (*actions, ("!", "bad item"), STOP)


def answer_prompt(item, hint, pinyin=False, lookup=True, before=""):
    """The prompt for an answer: in plain mode the hint and, on the next line, the ▶ marker."""
    return Prompt(f"   {before}{hint}\n   ▶ ", before + getattr(hint, "short", hint), item_actions(item, pinyin, lookup))


def expected_text(item):
    return {"mcq": lambda i: f"{i['answer']}. {i['answer_text']}",
            "cloze": lambda i: " ".join(b["answer"] for b in i["blanks"]),
            "fill": lambda i: i["word"], "rearrange": lambda i: i["zh"], "reply": lambda i: i["zh"],
            "translate": lambda i: i["zh"], "fix": lambda i: i["right"]}[item["kind"]](item)


def show_exercises(result, out=print, title="Exercises"):
    """Dry run: every item with its answer, nothing is asked."""
    out(f"\n== {title} (dry run, answers shown) ==")
    for n, item in enumerate(result["items"], 1):
        lines, _ = prompt_lines(item)
        out(f"\n{n}. [{TITLES[item['kind']]}]")
        for line in lines:
            out("   " + line)
        out(f"   answer: {'(already correct, nothing to fix)' if item.get('clean') else expected_text(item)}"
            + (f"   ({item['why']})" if item["kind"] == "fix" and not item.get("clean") else ""))
    for w in result["warnings"]:
        out(f"Warning: {w}")


# -------------------------------------------------------------------- grading

def parse_order(response, shuffled):
    """A rearrange answer as a sentence: from numbers like '3 1 2 4', or typed Chinese. None if invalid."""
    if CJK.search(response):
        return response
    digits = re.findall(r"\d", response)
    if sorted(digits) != [str(n) for n in range(1, len(shuffled) + 1)]:
        return None
    return "".join(shuffled[int(d) - 1] for d in digits)


def judge_prompt(item, answer):
    k = item["kind"]
    task = {"rearrange": f"Put these pieces in order to make a sentence meaning: {item.get('en')}",
            "reply": "Write the missing line of this dialogue (its meaning in English: " + str(item.get("en")) + "):\n"
                     + "\n".join(f"{t['speaker']}：{'____' if i == item['blank'] else t['zh']}" for i, t in enumerate(item.get("lines", []))),
            "translate": f"Translate into Chinese: {item.get('en')}",
            "fix": (f"This sentence was already correct, with nothing to fix: {item.get('right')} The learner rewrote it "
                    "anyway. Grade the rewrite: is it still natural Chinese with the same meaning?") if item.get("clean")
                   else f"Correct the mistake in this sentence: {item.get('wrong')}"}[k]
    required = item.get("word")
    return f"""You grade a Mandarin learner's answer to an HSK 4 exercise. Be fair, like a friendly teacher.
Task: {task}
Reference answer: {expected_text(item)}
Learner's answer: {answer}
{f"The answer must use the word {required}." if required else ""}
Steps: 1) Translate the learner's answer into English as literally as you can ("reading"). 2) Compare that meaning with the task. 3) Choose a verdict:
- "correct": natural Chinese with the same meaning as the reference. A different wording is fine.
- "acceptable": the meaning is right and every required word is used correctly, but there is a small slip a native speaker would fix, such as a missing 了 or 的, a wrong measure word (个 instead of 条, 本 or 张), or a redundant particle.
- "wrong": the meaning is different, a required word is missing or misused, there is a wrong or made-up word, the word order breaks Chinese grammar, or the sentence pattern is ungrammatical. Examples of "wrong": a time word placed after the verb (他练习每天), 是 placed before an adjective (厨房是大), 吗 on a statement, 他 instead of 她.
Do not mark an answer wrong just because it differs from the reference, lacks 了 or 的, or uses the wrong measure word: a wrong measure word is always "acceptable" when everything else is right.
"reason" is one short English sentence (you may quote Chinese words, never explain in Chinese). "better" is a natural corrected Chinese sentence when the verdict is acceptable or wrong, otherwise "".
Reply with ONLY a JSON object: {{"reading": "...", "verdict": "correct", "reason": "...", "better": ""}}"""


def parse_verdict(data):
    """"correct", "acceptable" or "wrong" from the judge's reply, or None if it is unusable.
    The older {"correct": true/false} shape is still understood."""
    if not isinstance(data, dict):
        return None
    verdict = str(data.get("verdict", "")).strip().lower()
    if verdict in ("correct", "acceptable", "wrong"):
        return verdict
    if data.get("correct") is True:
        return "correct"
    if data.get("correct") is False:
        return "wrong"
    return None


def explain_prompt(item, wrong):
    lines = "\n".join(f'{n}. The learner wrote "{w["yours"]}" where the retell has "{w["answer"]}".' for n, w in enumerate(wrong, 1))
    return f"""You help a Mandarin learner (HSK 4) who filled in the blanks of a short retell of a text they read.
The retell, with the right words: {item.get("text", "")}
The learner's wrong blanks:
{lines}
For each wrong blank, write ONE short English sentence of at most 20 words: what the learner's word means, and what the retell says there instead. Example: "填 means "to fill in"; the column is about her family (家庭)." You may quote Chinese words; never explain in Chinese.
Reply with ONLY a JSON object: {{"reasons": ["...", "..."]}}, one string per wrong blank, in the same order."""


def explain_blanks(item, given, wrong, llm):
    """Why each wrong blank of a retell cloze is wrong: [{"blank", "yours", "answer", "reason"}], one Qwen call.
    Blanks left empty have nothing to explain. If Qwen fails, [] (the marking stands without reasons)."""
    entries = [{"blank": i + 1, "yours": given[i], "answer": item["blanks"][i]["answer"]} for i in wrong if i < len(given)]
    if not entries:
        return []
    try:
        data = llm(explain_prompt(item, entries))
    except Exception:   # noqa: BLE001 (any failure only costs the reasons)
        return []
    reasons = data.get("reasons") if isinstance(data, dict) else None
    if not isinstance(reasons, list) or len(reasons) != len(entries) or not all(isinstance(r, str) and r.strip() for r in reasons):
        return []
    return [e | {"reason": r.strip()} for e, r in zip(entries, reasons)]


JUDGE_TEMPERATURE = 0.1  # low, so the same answer gets the same verdict from run to run


def judge_llm(prompt):
    return generate_json(prompt, temperature=JUDGE_TEMPERATURE)


def grade(item, response, llm=None):
    """Returns {"correct", "how", "judge", "expected", "missed"}. Exact match first; Qwen only for
    free-text answers that differ from the key."""
    if llm is None or llm is generate_json:  # the real model: judge at a low temperature
        llm = judge_llm
    k, response = item["kind"], response.strip()
    result = {"correct": False, "how": "exact", "judge": None, "expected": expected_text(item), "missed": []}
    if k == "fix" and claims_no_mistake(response):
        result.update(claimed_clean=True, correct=bool(item.get("clean")), missed=[] if item.get("clean") else [item["word"]])
        return result
    if k == "fix" and item.get("clean") and squash(response) == squash(item["right"]):
        return result | {"correct": True}   # left as it was: right, no Qwen needed
    if k == "mcq":
        result["correct"] = response.upper()[:1] == item["answer"]
        return result
    if k == "cloze":
        given = response.replace("，", " ").replace(",", " ").split()
        wrong = [i for i, b in enumerate(item["blanks"]) if i >= len(given) or squash(given[i]) != squash(b["answer"])]
        result.update(correct=not wrong, missed=[item["blanks"][i]["answer"] for i in wrong],
                      reasons=explain_blanks(item, given, wrong, llm))
        return result
    answer = parse_order(response, item["shuffled"]) if k == "rearrange" else response
    if answer is None:
        return result
    if squash(answer) == squash(expected_text(item)):
        result["correct"] = True
        return result
    if k == "fill":
        result["missed"] = [item["word"]]
        return result
    word = item.get("word")
    if not CJK.search(answer) or (word and word not in answer):
        result["how"] = "rule"
        result["missed"] = [word] if word and word not in answer else []
        return result
    result["how"] = "judge"
    try:
        verdict = llm(judge_prompt(item, answer))
    except ValueError as e:
        result["how"], result["judge"] = "judge_failed", str(e)
        return result
    result["judge"] = verdict
    result["verdict"] = parse_verdict(verdict)
    if result["verdict"] is None:
        result["how"] = "judge_failed"
    result["correct"] = result["verdict"] in ("correct", "acceptable")
    if not result["correct"] and word:
        result["missed"] = [word]
    return result


# -------------------------------------------------------------------- session

TYPED_KINDS = ("cloze", "fill", "reply", "translate", "fix")  # answers typed in Chinese: dictation can slip
EMOJI = {"mcq": "🧠", "cloze": "🧩", "fill": "✏️", "rearrange": "🔀", "reply": "💬", "translate": "🌐", "fix": "🔧"}


def log_run(path, date, run):
    data = _load(path) or {"date": date, "runs": []}
    data["runs"] = [r for r in data["runs"] if r["started"] != run["started"]] + [run]
    write_json(path, data)


def new_run():
    return {"started": datetime.now().isoformat(timespec="seconds"), "items": [], "finished": False}


def item_words(item):
    if item["kind"] == "cloze":
        return [b["answer"] for b in item["blanks"]]
    return item.get("words") or ([item["word"]] if item.get("word") else [])


def question_data(item, n, total):
    """A question as plain values, without its answer: what the web page needs to draw it."""
    k = item["kind"]
    bag = item.get("bag") or []
    data = {"kind": k, "title": TITLES[k], "n": n, "total": total, "text": item.get("section"),
            "warmup": bool(item.get("warmup")), "bag": bag if len(bag) > 1 else []}
    if k == "mcq":
        data.update(q=item["q"], options=item["options"])
    elif k == "cloze":
        data.update(parts=blank_cloze(item).replace("____ ____", "________").split("____"),
                    pinyin=[b["pinyin"] for b in item["blanks"]])
    elif k == "fill":
        data.update(parts=blank_sentence(item).split("____"), pinyin=[item.get("pinyin", "")], en=item["en"])
    elif k == "rearrange":
        data.update(pieces=item["shuffled"], en=item["en"])
    elif k == "reply":
        data.update(lines=[{"speaker": t["speaker"], "zh": None if i == item["blank"] else t["zh"]}
                           for i, t in enumerate(item["lines"])], en=item["en"])
    elif k == "translate":
        data.update(en=item["en"], word=item.get("word", ""))
    else:
        shown = shown_sentence(item)
        data.update(sentence=shown, en=item.get("en", ""), word=required_word(item) or "")
    return data


def required_word(item):
    """The word an answer must use, checked before it is marked. A correction must keep the word it practises,
    when the sentence shown has it (when the mistake is that word missing, saying so would give it away)."""
    if item["kind"] == "translate":
        return item.get("word")
    if item["kind"] == "fix":
        shown = shown_sentence(item)
        return item.get("word") if item.get("word") and item["word"] in shown else None
    return None


MEASURE_WORDS = set("个条本张只件位双把台辆家间座棵朵块片杯瓶碗份节篇首封层段场次遍趟顿口头匹支根颗套部架所盒袋包斤")


def measure_slip(yours, solution):
    """The measure word of the solution that the answer has another one in place of (条 for 个), or ""."""
    matcher = difflib.SequenceMatcher(None, yours, solution, autojunk=False)
    for op, a1, a2, b1, b2 in matcher.get_opcodes():
        if op == "replace" and a2 - a1 == b2 - b1 == 1 and solution[b1] in MEASURE_WORDS and yours[a1] in MEASURE_WORDS:
            return solution[b1]
    return ""


def result_data(item, response, graded):
    """How an answer was judged, as plain values: verdict good, slip, bad, skipped or flagged."""
    how, judge = graded["how"], graded.get("judge") or {}
    verdict = ("flagged" if how == "flagged" else "skipped" if how == "skipped"
               else "slip" if graded["correct"] and graded.get("verdict") == "acceptable"
               else "good" if graded["correct"] else "bad")
    yours = response.strip()
    if item["kind"] == "rearrange" and yours:
        yours = parse_order(yours, item["shuffled"]) or yours
    if item["kind"] == "fix" and graded.get("claimed_clean"):
        yours = shown_sentence(item)   # answering "ok" keeps the shown sentence as your answer, not the word "ok"
    answer = item["right"] if item["kind"] == "fix" else graded["expected"]
    better = judge.get("better") or ""
    return {"verdict": verdict, "how": how, "yours": yours, "answer": answer,
            "better": "" if squash(better) == squash(answer) else better, "reason": judge.get("reason") or "",
            "why": item.get("why", "") if item["kind"] == "fix" and not item.get("clean") else "",
            "clean": bool(item.get("clean")), "claimed_clean": bool(graded.get("claimed_clean")),
            "measure": measure_slip(yours, better or answer) if verdict in ("slip", "bad") else "",
            "reasons": graded.get("reasons") or []}


def needs_more(item, response):
    """Why a typed answer can't be judged yet, or None. An answer in no Chinese, or a translation that leaves
    out the word being practised, is asked again rather than marked wrong: it's a slip of reading, not of
    Chinese."""
    said = response.strip()
    if item["kind"] not in ("translate", "reply", "fix") or not said or said in (":q", "!") or said.startswith(("?", ":")):
        return None
    if item["kind"] == "fix" and claims_no_mistake(said):
        return None
    if not CJK.search(said):
        return "Answer in Chinese"
    word = required_word(item)
    if word and word not in said:
        return f"Your sentence doesn't use {word} yet: add it"
    return None


def drawn_line(line, part="question", by="   "):
    """A line the web page draws from data (a question's, or its verdict's), so it leaves it out: tagged `part`."""
    line = indent(line, by)
    return Prompt(line, line.short if isinstance(line, Prompt) else line, getattr(line, "actions", None) or [],
                  getattr(line, "progress", None), {**(getattr(line, "data", None) or {}), "part": part})


def ask_items(items, run, log_path, date, llm=generate_json, inp=input, out=print, lookup=None):
    """Ask the items one by one and grade them, adding each result to `run` and saving the log
    after every item. Enter skips an item and ! flags a bad one. Returns True if every item was
    asked, False if you stopped (:q, Ctrl-C or the input ended). With a `lookup`, typing an unknown
    word (or ?word) looks it up and asks the same item again. A bare ? shows or hides the pinyin of
    the blanks (fill and cloze); whether it was used is logged as `pinyin_hint`."""
    from lookup import lookup_query  # noqa: PLC0415
    total = len(items)
    try:
        for i, item in enumerate(items, 1):
            lines, hint = prompt_lines(item)
            out(Prompt(f"\n{EMOJI[item['kind']]} {i}/{total} · {TITLES[item['kind']]}", progress=(i, total),
                       data={"question": question_data(item, i, total),
                             "check": {"solution": expected_text(item) if item["kind"] in TYPED_KINDS else ""}}))
            for line in lines:
                out(drawn_line(line))
            started = time.time()
            if lookup and item["kind"] == "mcq":
                hint = Prompt(hint + ", or type a word you don't know", hint)
            pinyin = hinted = False
            response = inp(answer_prompt(item, hint, pinyin, lookup))
            while (query := lookup_query(response, item)) is not None:
                if not query and item["kind"] in HINT_KINDS:
                    pinyin, hinted = not pinyin, True
                    lines, hint = prompt_lines(item, pinyin)
                    out(drawn_line(""))
                    for line in lines:
                        out(drawn_line(line))
                    response = inp(answer_prompt(item, hint, pinyin, lookup))
                    continue
                if not lookup:
                    break
                lookup(query, item)
                response = inp(answer_prompt(item, hint, pinyin, lookup, "↩️ Back to the question: "))
            while item["kind"] == "rearrange" and response.strip() and response.strip() not in (":q", "!") \
                    and parse_order(response, item["shuffled"]) is None:
                response = inp(answer_prompt(item, f"Use each number 1-{len(item['shuffled'])} once, or type the sentence", pinyin, lookup))
            while (missing := needs_more(item, response)):
                again = answer_prompt(item, f"{missing}, or press Enter to skip", pinyin, lookup)
                again.data = {"retry": missing, "word": item.get("word", "")}
                response = inp(again)
            if response.strip() == ":q":
                return False
            expected = expected_text(item)
            said = []
            if response.strip() == "!":
                graded = {"correct": False, "how": "flagged", "judge": None, "expected": expected, "missed": []}
                said.append(f"   🚩 Flagged as a bad item, not counted. (Answer was: {expected})")
            elif not response.strip():
                graded = {"correct": False, "how": "skipped", "judge": None, "expected": expected,
                          "missed": item_words(item)}
                said.append(f"   ⏭️ Skipped. Answer: {expected}")
            else:
                graded = grade(item, response, llm)
                if item["kind"] == "fix" and (item.get("clean") or graded.get("claimed_clean")):
                    if graded["correct"] and graded["how"] == "judge":   # changed, but still right
                        said.append(f"   {'🟡' if graded.get('verdict') == 'acceptable' else '✅'} Accepted: "
                                    f"{graded['judge'].get('reason', '')}")
                        said.append(f"      It was already correct: {item['right']}")
                    elif graded["correct"]:
                        said.append("   ✅ Correct, nothing needed fixing" + (": the sentence was already correct" if not graded.get("claimed_clean") else ""))
                    elif item.get("clean"):
                        said.append(f"   ❌ That sentence was already correct, nothing to fix: {item['right']}")
                        if graded["how"] == "judge" and (graded["judge"] or {}).get("reason"):
                            said.append(f"   🧐 Your change: {graded['judge']['reason']}")
                        if graded["how"] == "judge_failed":
                            said.append("   ⚠️ Qwen could not judge this one, counted as wrong (see the log).")
                    else:
                        said.append(f"   ❌ There was a mistake. Answer: {item['right']}")
                        said.append(f"   💡 {item['why']}")
                elif graded["correct"] and graded["how"] == "exact":
                    said.append("   ✅ Correct")
                elif graded["correct"] and graded.get("verdict") == "acceptable":
                    said.append(f"   🟡 Accepted, with a small slip: {graded['judge'].get('reason', '')}")
                    if graded["judge"].get("better"):
                        said.append(f"      More natural: {graded['judge']['better']}")
                    said.append(f"      Reference: {expected}")
                elif graded["correct"]:
                    said.append(f"   ✅ Correct, accepted as an alternative: {graded['judge'].get('reason', '')}")
                    said.append(f"      Reference: {expected}")
                else:
                    said.append(f"   ❌ Answer: {expected}")
                    if graded["how"] == "judge":
                        said.append(f"   🧐 Not accepted: {(graded['judge'] or {}).get('reason', '')}")
                        if (graded["judge"] or {}).get("better"):
                            said.append(f"      More natural: {graded['judge']['better']}")
                    if graded["how"] == "judge_failed":
                        said.append("   ⚠️ Qwen could not judge this one, counted as wrong (see the log).")
                    for r in graded.get("reasons") or []:
                        said.append(f"   🧐 {r['yours']} → {r['answer']}: {r['reason']}")
                if item["kind"] == "fix" and not graded["correct"] and not item.get("clean") and not graded.get("claimed_clean"):
                    said.append(f"   💡 {item['why']}")
            out(Prompt(said[0], data={"result": result_data(item, response, graded)}))
            for line in said[1:]:
                out(drawn_line(line, "result", by=""))
            run["items"].append({"n": len(run["items"]) + 1, "kind": item["kind"], "section": item.get("section"),
                                 "response": response, "seconds": round(time.time() - started, 1), "shown": [i, total],
                                 "item": item, **graded,
                                 **({"pinyin_hint": hinted} if item["kind"] in HINT_KINDS else {}),
                                 **({"warmup": item["warmup"]} if item.get("warmup") else {})})
            log_run(log_path, date, run)
    except (KeyboardInterrupt, EOFError):
        return False
    return True


def finish_run(run, log_path, date, finished, out=print, summary=True):
    run["finished"] = finished
    log_run(log_path, date, run)
    if summary:
        summarize(run, out)


def run_session(result, log_path, date, llm=generate_json, inp=input, out=print):
    """Ask every item in one go (used by tests and simple runs). The lesson itself uses ask_items
    section by section."""
    run = new_run()
    out(f"\n🏁 Practice: {len(result['items'])} items. Enter skips, ! flags a bad item, :q stops.")
    finished = ask_items(result["items"], run, log_path, date, llm, inp, out)
    finish_run(run, log_path, date, finished, out)
    return run


def summarize(run, out=print):
    flagged = sum(i["how"] == "flagged" for i in run["items"])
    done = [i for i in run["items"] if i["how"] != "flagged"]
    if not done:
        out("\nNo items answered.")
        return
    warm = [i for i in done if i.get("warmup")]  # old items, kept out of the lesson's score
    lesson = [i for i in done if not i.get("warmup")]
    out("")
    if warm:
        out(f"🔥 Warm-up: {sum(i['correct'] for i in warm)}/{len(warm)} correct")
    if lesson:
        out(f"🎯 Result: {sum(i['correct'] for i in lesson)}/{len(lesson)} correct")
    for kind in ORDER:
        mine = [i for i in lesson if i["kind"] == kind]
        if mine:
            right = sum(i["correct"] for i in mine)
            mark = "✅" if right == len(mine) else "❌" if right == 0 else "🟡"
            out(f"   {mark} {TITLES[kind]}: {right}/{len(mine)}")
    missed = sorted({w for i in done if not i["correct"] for w in (i["missed"] or item_words(i["item"]))})
    if missed:
        out("   🔁 To revisit: " + " ".join(missed))
    if flagged:
        out(f"   🚩 Flagged as bad items: {flagged} (not counted)")
    if not run["finished"]:
        out("   ⏹️ (stopped early)")
