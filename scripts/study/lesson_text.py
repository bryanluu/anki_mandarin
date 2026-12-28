"""Reading practice for the daily lesson: dialogues, comprehension questions and a retell cloze.

Used by ai_lesson.py (step 3 of 6). Qwen writes the text and this module checks it in code:
target words and the grammar pattern must appear, multiple-choice options are shuffled here
(so Qwen's answer position does not leak), and the retell cloze blanks are chosen in code so
that grading can be an exact match.
"""
import json
import random
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils.ollama_client import generate_json  # noqa: E402

CJK = re.compile(r"[\u4e00-\u9fff]")
MAX_TARGETS = 8      # more target words than this go in the word cards only
REVIEW_WORDS = 6     # known words used when a text has no new words
DESCRIPTORS = {"动词", "形容词", "副词", "名词", "主语", "宾语", "短语", "动词短语", "条件", "情况", "变化", "结果"}


class LessonTextError(Exception):
    pass


def _norm(text):
    return "".join(unicodedata.normalize("NFKC", text).split())


# ------------------------------------------------------------ grammar checking

def grammar_forms(grammar):
    """The pattern's forms: "来得及 / 来不及" is a pair, and either form uses the grammar point."""
    grammar = grammar or {}
    pattern = str(grammar.get("pattern") or "").strip()
    if not pattern or pattern == "None":
        pattern = str(grammar.get("name") or "")
    return [f for f in pattern.split(" / ") if f.strip()] or [""]


def grammar_markers(grammar, form=0):
    """Loose check list for a textbook grammar point: fragments (as tuples of alternatives)
    that a dialogue using the pattern should contain, in order. Descriptor words such as
    动词 or 主语, optional parts in brackets and placeholders like × are ignored. `form` picks
    one of the pattern's forms (see grammar_forms)."""
    forms = grammar_forms(grammar)
    pattern = re.sub(r"[（(][^）)]*[）)]", " ", forms[min(form, len(forms) - 1)])
    markers = []
    for frag in re.findall(r"[\u4e00-\u9fff/]+", pattern):
        alts = tuple(a for a in frag.split("/") if a)
        if alts and not all(a in DESCRIPTORS for a in alts):
            markers.append(alts)
    return markers


def pattern_gap(text, grammar):
    """What is missing for the closest of the pattern's forms (empty if one of them is used)."""
    gaps = [missing_markers(text, grammar_markers(grammar, n)) for n in range(len(grammar_forms(grammar)))]
    return min(gaps, key=len)


def missing_markers(text, markers):
    """Fragments that do not appear in order in the text."""
    pos, missing = 0, []
    for alts in markers:
        hits = [(text.find(a, pos), a) for a in alts if text.find(a, pos) != -1]
        if not hits:
            missing.append("/".join(alts))
            continue
        start, alt = min(hits)
        pos = start + len(alt)
    return missing


# ------------------------------------------------------------------- dialogues

def dialogue_prompt(section, targets, feedback=None):
    g = section.grammar or {}
    words = "\n".join(f"- {w['word']} ({w['pinyin']}): {w.get('english', '')}" for w in targets)
    if g:
        examples = "\n".join(f"- {e}" for e in g.get("examples", []))
        grammar = f"{g.get('name', '')}, pattern: {g.get('pattern') or g.get('name', '')}\nTextbook examples:\n{examples}"
    else:
        grammar = "none, just write a natural dialogue"
    prompt = f"""You are writing reading practice for an HSK 4 Mandarin learner.
Setting: {section.scene or 'a daily-life situation'}

Target words (use every one exactly as written, as natural vocabulary):
{words}

Grammar point to use at least once: {grammar}

Reply with ONLY a JSON object shaped like this:
{{"dialogue": [{{"speaker": "A", "zh": "...", "en": "..."}}],
 "mcqs": [{{"q": "...", "options": ["...", "...", "...", "..."], "answer": "B"}}]}}

Rules:
- dialogue: 5 or 6 turns between two people (use the names from the setting, or A and B), each turn at most 35 characters, simple HSK 3-4 vocabulary apart from the target words.
- Every target word appears in the dialogue, and the grammar point is used correctly, like the textbook examples.
- mcqs: exactly 2 questions in simple Chinese about the dialogue, of two different kinds from this list: why someone does or says something; what follows from what was said (an inference, not a quote); what happens first or next; a detail from the second half of the dialogue; who said or wants something. The answer must not be a phrase copied from the first two turns. Each has 4 short Chinese options (at most 20 characters), exactly one correct, all four plausible, and "answer" is its letter A, B, C or D."""
    if feedback:
        prompt += "\n\nYour previous attempt had these problems, fix them:\n- " + "\n- ".join(feedback)
    return prompt


def validate_dialogue(data, section, targets):
    """Return (hard problems, soft problems, missing target words). Hard problems always fail;
    soft ones (missing words, grammar pattern) can be accepted on the last attempt."""
    if not isinstance(data, dict):
        return ["reply is not a JSON object"], [], []
    hard, soft, missing = [], [], []
    turns = data.get("dialogue")
    if not isinstance(turns, list) or not 4 <= len(turns) <= 8:
        hard.append("dialogue must have 4 to 8 turns")
        turns = []
    speakers = set()
    for t in turns:
        if not isinstance(t, dict):
            hard.append("each turn must be an object")
            continue
        speaker, zh, en = (str(t.get(k, "")).strip() for k in ("speaker", "zh", "en"))
        if not speaker or len(speaker) > 8 or not CJK.search(zh) or len(zh) > 50 or not en:
            hard.append(f"bad turn: {speaker}: {zh}")
        speakers.add(speaker)
    if turns and len(speakers) < 2:
        hard.append("dialogue needs two speakers")
    text = "".join(str(t.get("zh", "")) for t in turns if isinstance(t, dict))
    missing = [w["word"] for w in targets if w["word"] not in text]
    if missing:
        soft.append("these target words are missing from the dialogue: " + ", ".join(missing))
    gap = pattern_gap(text, section.grammar)
    if gap:
        soft.append("the grammar pattern is not used, missing: " + ", ".join(gap))

    mcqs = data.get("mcqs")
    if not isinstance(mcqs, list) or len(mcqs) != 2:
        hard.append("mcqs must have exactly 2 questions")
    else:
        for m in mcqs:
            opts = [str(o).strip() for o in m.get("options", [])] if isinstance(m, dict) and isinstance(m.get("options"), list) else []
            ok = (isinstance(m, dict) and CJK.search(str(m.get("q", ""))) and len(opts) == 4 and len(set(opts)) == 4
                  and all(o and len(o) <= 24 for o in opts) and str(m.get("answer", "")).strip().upper() in list("ABCD"))
            if not ok:
                hard.append("each mcq needs a Chinese question, 4 different short options and an answer letter A-D")
                break
        else:
            opening = "".join(str(t.get("zh", "")) for t in (turns or [])[:2] if isinstance(t, dict))
            if all(too_easy(m, opening) for m in mcqs):
                soft.append(TOO_EASY)
    return hard, soft, missing


TOO_EASY = "both questions are answered word for word by the first two turns: ask about later turns, reasons or inferences"


def too_easy(mcq, opening):
    """The correct option is copied straight from the opening turns."""
    answer = str(mcq["options"]["ABCD".index(str(mcq["answer"]).strip().upper())]).strip("。？！，. ")
    return len(answer) >= 2 and answer in opening


def normalize_dialogue(data, seed):
    """Clean turns and shuffle each question's options (deterministically from seed)."""
    turns = [{"speaker": str(t["speaker"]).strip(), "zh": str(t["zh"]).strip(), "en": str(t["en"]).strip()}
             for t in data["dialogue"]]
    rnd = random.Random(seed)
    mcqs = []
    for m in data["mcqs"]:
        options = [str(o).strip() for o in m["options"]]
        correct = options["ABCD".index(str(m["answer"]).strip().upper())]
        rnd.shuffle(options)
        mcqs.append({"q": str(m["q"]).strip(), "options": options,
                     "answer": "ABCD"[options.index(correct)], "answer_text": correct})
    return {"dialogue": turns, "mcqs": mcqs}


def generate_dialogue(section, targets, llm=generate_json, attempts=3, seed=""):
    """Returns (dialogue and questions, warnings). A last attempt that only misses a quarter
    of the target words or the grammar pattern is accepted with warnings."""
    hard, soft, feedback = [], [], None
    for attempt in range(attempts):
        try:
            data = llm(dialogue_prompt(section, targets, feedback))
        except ValueError as e:
            hard, soft, feedback = [str(e)], [], None
            continue
        hard, soft, missing = validate_dialogue(data, section, targets)
        if not hard and not [s for s in soft if s != TOO_EASY] and (not soft or attempt == attempts - 1):
            return normalize_dialogue(data, seed), []  # easy questions are worth another try, not a warning
        feedback = hard + soft
        if attempt == attempts - 1 and not hard and len(missing) <= len(targets) // 4:
            return normalize_dialogue(data, seed), [s for s in soft if s != TOO_EASY]
    raise LessonTextError("; ".join(hard + soft))


# ----------------------------------------------------------------- retell cloze

def make_cloze(text, words, max_blanks=5):
    """Blank target words (2+ characters) in the text. The blanks and their answers are chosen
    here, in code. Longer words are matched first so blanks never overlap."""
    spans = []
    for w in sorted((w for w in words if len(w["word"]) >= 2), key=lambda w: -len(w["word"])):
        for m in re.finditer(re.escape(w["word"]), text):
            if not any(m.start() < e and s < m.end() for s, e, _ in spans):
                spans.append((m.start(), m.end(), w))
                break
    spans.sort(key=lambda s: s[0])
    if len(spans) > max_blanks:
        step = (len(spans) - 1) / (max_blanks - 1)
        spans = [spans[round(i * step)] for i in range(max_blanks)]
    parts, last, blanks = [], 0, []
    for start, end, w in spans:
        parts += [text[last:start], f"____（{w['pinyin']}）"]
        blanks.append({"answer": w["word"], "pinyin": w["pinyin"]})
        last = end
    parts.append(text[last:])
    return {"text": text, "cloze": "".join(parts), "blanks": blanks}


def retell_prompt(item, blankable, feedback=None):
    lines = "\n".join(f"{t['speaker']}：{t['zh']}" for t in item["dialogue"])
    words = ", ".join(w["word"] for w in blankable)
    prompt = f"""Here is a short Mandarin dialogue:
{lines}

Retell what happens as a short passage of 3 to 5 sentences in the third person, in simple HSK 3-4 Chinese, 50 to 140 characters in total. Use at least {min(4, len(blankable))} of these words exactly as written: {words}.

Reply with ONLY a JSON object: {{"retell": "..."}}"""
    if feedback:
        prompt += "\n\nYour previous attempt had these problems, fix them:\n- " + "\n- ".join(feedback)
    return prompt


def generate_retell(item, llm=generate_json, attempts=3):
    """A retell cloze for one dialogue, or None if it has fewer than two blankable words."""
    blankable = [w for w in item["targets"] if len(w["word"]) >= 2]
    if len(blankable) < 2:
        return None
    need, feedback, problems = min(3, len(blankable)), None, []
    for _ in range(attempts):
        try:
            data = llm(retell_prompt(item, blankable, feedback))
        except ValueError as e:
            problems, feedback = [str(e)], None
            continue
        text = str(data.get("retell", "")).strip() if isinstance(data, dict) else ""
        if not CJK.search(text) or not 40 <= len(text) <= 200:
            problems = ["the retell must be a Chinese passage of 50 to 140 characters"]
        else:
            cloze = make_cloze(text, blankable)
            if len(cloze["blanks"]) >= need:
                cloze["section"] = item["section"]
                return cloze
            problems = [f"use at least {need} of the target words exactly as written: "
                        + ", ".join(w["word"] for w in blankable)]
        feedback = problems
    raise LessonTextError("; ".join(problems))


# ---------------------------------------------------------------- the whole day

def section_targets(day):
    """{section id: (target words, is_review)}. New words belong to the first text that has them;
    a text with no new words falls back to its known words as review."""
    new = {_norm(w["word"]): w for w in day.new_words}
    assigned, out = set(), {}
    for sec in day.sections:
        mine = []
        for w in sec.words:
            key = _norm(w["word"])
            if key in new and key not in assigned and w["pos"]:
                mine.append(new[key])
                assigned.add(key)
        if mine:
            out[sec.id] = (mine, False)
        else:
            out[sec.id] = ([w for w in sec.words if w["pos"]][:REVIEW_WORDS], True)
    return out


def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8")) if Path(path).exists() else {}


def write_json(path, data):
    """Write the file in one go: leaving in the middle keeps the old one instead of half a new one."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    part.replace(path)


def _save(path, key, value):
    data = _load(path)
    data[key] = value
    write_json(path, data)


def build_lesson_text(day, cache_path, date, llm=generate_json, regenerate=False, out=print):
    """One dialogue (with 2 questions) per text, plus one retell cloze for the day. Saved to the
    day's file after each step, and reused on a rerun unless regenerate is set."""
    cached = {} if regenerate else _load(cache_path).get("lesson_text", {})
    old = {it["section"]: it for it in cached.get("items", [])}
    items, failed, fresh = [], {}, set()
    for sec in day.sections:
        targets, review = section_targets(day)[sec.id]
        if not targets:
            out(f"[{sec.id}] no words to build a dialogue from, skipped")
            continue
        used = targets[:MAX_TARGETS]
        names = [w["word"] for w in used]
        if sec.id in old and old[sec.id]["target_words"] == names:
            out(f"[{sec.id}] dialogue (cached)")
            items.append(old[sec.id])
            continue
        out(f"[{sec.id}] dialogue ...")
        try:
            result, warnings = generate_dialogue(sec, used, llm, seed=f"{date}-{sec.id}")
        except LessonTextError as e:
            failed[sec.id] = str(e)
            continue
        fresh.add(sec.id)
        items.append({"section": sec.id, "scene": sec.scene, "review": review, "targets": used,
                      "target_words": names, "extra_words": [w["word"] for w in targets[MAX_TARGETS:]],
                      "warnings": warnings, **result})
        _save(cache_path, "lesson_text", {"items": items, "retell": None})

    retell = None
    if items:
        best = max(items, key=lambda it: sum(len(w["word"]) >= 2 for w in it["targets"]))
        previous = cached.get("retell")
        if previous and previous["section"] == best["section"] and best["section"] not in fresh:
            out("retell cloze (cached)")
            retell = previous
        else:
            out("retell cloze ...")
            try:
                retell = generate_retell(best, llm)
            except LessonTextError as e:
                failed["retell"] = str(e)
        _save(cache_path, "lesson_text", {"items": items, "retell": retell})
    return {"items": items, "retell": retell, "failed": failed}


# -------------------------------------------------------------------- display

def show_reading(result, answers=True):
    """Print the dialogues. With answers=False the questions and the cloze are left for the quiz."""
    for it in result["items"]:
        print(f"\n== Reading: {it['section']}{' (review words)' if it['review'] else ''} ==")
        print(it.get("scene") or "")
        for t in it["dialogue"]:
            print(f"  {t['speaker']}：{t['zh']}   ({t['en']})")
        for n, m in enumerate(it["mcqs"] if answers else [], 1):
            print(f"  Q{n}. {m['q']}")
            for letter, opt in zip("ABCD", m["options"]):
                print(f"      {letter}. {opt}")
            print(f"      answer: {m['answer']}")
        if it["extra_words"]:
            print(f"  (not in the dialogue, cards only: {', '.join(it['extra_words'])})")
        for w in it["warnings"]:
            print(f"  Warning: {w}")
    r = result["retell"]
    if r and answers:
        print("\n== Retell cloze ==")
        print(r["cloze"])
        print("  answers:", ", ".join(b["answer"] for b in r["blanks"]))
    for key, why in result["failed"].items():
        print(f"\nFailed ({key}, rerun to retry): {why}")


def show_grammar(sections, notes=None):
    print("\n== Grammar ==")
    notes = notes or {}
    for s in sections:
        g = s.grammar
        if not g:
            continue
        pattern = g.get("pattern")
        print(f"{s.id}: {g.get('name')}" + (f"   {pattern}" if pattern and pattern != "None" else ""))
        note = notes.get(s.id) or {}
        if note:
            print(f"  {note['meaning']}\n  {note['structure']}" + "".join(f"\n  - {u}" for u in note["usage"]))
        translations = note.get("translations", [])
        for n, e in enumerate(g.get("examples", []), 1):
            print(f"  {n}. {e}" + (f" ({translations[n - 1]})" if n <= len(translations) else ""))
        if note.get("other_uses"):
            print(f"  Also: {note['other_uses']}")
