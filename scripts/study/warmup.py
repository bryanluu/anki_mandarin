"""Warm-up: items missed in earlier lessons come back before the new material (step 6 of 6).

There is no queue file. The study logs already hold every answer, so the queue is worked out by
replaying them: a missed item is due the next day, a correct answer moves it on by three days, and
a second correct answer drops it. After a miss the same item is asked again; after a correct answer
Qwen writes a fresh item for the same word.
"""
import hashlib
import json
from datetime import date as Date, timedelta
from pathlib import Path

from exercises import (expected_text, generate_batch, generate_json, shuffle_chunks, squash,
                       with_clean)
from lesson_text import _load, _save

MAX_ITEMS = 6
AFTER_MISS, AFTER_CORRECT = 1, 3  # days until the item is due again
CORRECT_TO_DROP = 2
FRESH_KINDS = {"fill": "fill", "translate": "translate", "fix": "fix", "reply": "translate"}


# ----------------------------------------------------------------------- queue

def item_id(item):
    """The same exercise gets the same id in every run."""
    return hashlib.sha1(f"{item['kind']}|{squash(item.get('text') or expected_text(item))}".encode()).hexdigest()[:10]


def days_after(day, days):
    return (Date.fromisoformat(day) + timedelta(days=days)).isoformat()


def load_logs(folder, date, out=print):
    """The study logs up to and including `date`, oldest first. An unreadable one is skipped."""
    logs = []
    for path in sorted(Path(folder).glob("*.json")):
        try:
            log = json.loads(path.read_text(encoding="utf-8"))
            day = Date.fromisoformat(log.get("date") or path.stem).isoformat()
            runs = log["runs"]
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            out(f"⚠️ warm-up: study log {path.name} skipped ({type(e).__name__}: {e})")
            continue
        if day <= date:
            logs.append({"date": day, "runs": runs})
    return sorted(logs, key=lambda log: log["date"])


def build_queue(logs):
    """Replay the logs. Returns the open entries, in the order they were first missed:
    {"id", "original", "item" (what to ask again), "corrects", "fresh" (ask a new item), "due"}."""
    queue, banned = {}, set()
    for log in logs:
        day = log["date"]
        for record in (r for run in log["runs"] for r in run.get("items", [])):
            item = record.get("item")
            if not item or item["kind"] in ("mcq", "cloze"):  # these make no sense without the reading
                continue
            if record.get("warmup"):
                entry = queue.get(record["warmup"])
                if entry:
                    replay_warmup(queue, banned, entry, record, day)
                continue
            key = item_id(item)
            if record["how"] == "flagged":
                banned.add(key)
                queue.pop(key, None)
            elif not record["correct"] and key not in banned:
                again = dict(item)
                entry = queue.setdefault(key, {"id": key, "corrects": 0})
                entry.update(original=again, item=again, fresh=False, due=days_after(day, AFTER_MISS))
    return list(queue.values())


def replay_warmup(queue, banned, entry, record, day):
    if record["how"] == "flagged" and record["item"].get("fresh"):  # only that new item was bad
        entry.update(item=entry["original"], fresh=True, due=days_after(day, AFTER_MISS))
    elif record["how"] == "flagged":
        banned.add(entry["id"])
        del queue[entry["id"]]
    elif record["correct"]:
        entry["corrects"] += 1
        entry.update(fresh=True, due=days_after(day, AFTER_CORRECT))
        if entry["corrects"] >= CORRECT_TO_DROP:
            del queue[entry["id"]]
    else:
        entry.update(item={k: v for k, v in record["item"].items() if k != "warmup"}, fresh=False,
                     due=days_after(day, AFTER_MISS))


def due_items(queue, date, limit=MAX_ITEMS):
    """(entries to ask today, how many more are due). The most overdue come first."""
    due = sorted((e for e in queue if e["due"] <= date), key=lambda e: e["due"])
    return due[:limit], len(due[limit:])


# ----------------------------------------------------------------- fresh items

def fresh_target(item):
    """(kind, word, pinyin) of the new item to write, or None if this one can only be asked again."""
    kind = FRESH_KINDS.get(item["kind"])
    word = item.get("word") or next(iter(item.get("words") or []), None)
    return (kind, word, item.get("pinyin", "")) if kind and word else None


def fresh_item(entry, date, lesson_words, llm):
    """A new item for the entry's word, or None if Qwen could not write a different one."""
    kind, word, pinyin = fresh_target(entry["original"])
    info = (lesson_words or {}).get(word) or {"word": word, "pinyin": pinyin, "english": ""}
    seen = {squash(expected_text(i)) if i["kind"] != "fill" else squash(i["zh"]) for i in (entry["original"], entry["item"])}
    for attempt in range(2):
        items, _ = generate_batch(kind, [info], 1, llm, seed=f"{date}-{entry['id']}-{attempt}")
        if items and squash(items[0].get("zh") or items[0].get("right")) not in seen:
            item = {**items[0], "fresh": True}
            if kind == "fill":
                item["pinyin"] = info["pinyin"] or pinyin
            return with_clean([item], f"{date}-{entry['id']}")[0]
    return None


def warmup_today(logs_dir, date):
    """(done, answered): whether today's warm-up is over, and how many warm-up answers were given today.
    A run passed it if it logged the step "warmup", or (logs from before that step) passed any later step:
    the warm-up comes first. A warm-up that was stopped part way goes on with what is left of the day's
    MAX_ITEMS, so resuming the lesson does not start a new one."""
    path = Path(logs_dir) / f"{date}.json"
    try:
        runs = json.loads(path.read_text(encoding="utf-8")).get("runs", [])
    except (OSError, ValueError):
        return False, 0
    done = any(run.get("passed") for run in runs)  # "warmup", or a later step
    answered = sum(1 for run in runs for r in run.get("items", []) if r.get("warmup"))
    return done, answered


def meaning_of(sentence, llm):
    """The English meaning of a sentence, for a correction written before items carried one (or "")."""
    try:
        reply = llm(f"Translate this Chinese sentence into natural English. Reply with ONLY a JSON object: "
                    f'{{"en": "..."}}\n\n{sentence}')
    except Exception:  # noqa: BLE001 (no meaning is better than no warm-up)
        return ""
    return str((reply or {}).get("en", "")).strip() if isinstance(reply, dict) else ""


def build_warmup(logs_dir, cache_path, date, lesson_words=None, llm=generate_json, regenerate=False, out=print,
                 limit=MAX_ITEMS):
    """Today's warm-up: {"items", "waiting", "warnings"}. The logs are only read. Fresh items are
    kept in the day's file, so a rerun does not write them again."""
    chosen, waiting = due_items(build_queue(load_logs(logs_dir, date, out)), date, limit)
    cached = {} if regenerate else _load(cache_path).get("warmup", {})
    meanings = {} if regenerate else _load(cache_path).get("warmup_meanings", {})
    items, warnings, made, meant = [], [], False, False
    for entry in chosen:
        item = entry["item"]
        if entry["fresh"] and fresh_target(entry["original"]):
            word = fresh_target(entry["original"])[1]
            if entry["id"] not in cached:
                out(f"warm-up: new item for {word} ...")
                new = fresh_item(entry, date, lesson_words, llm)
                if new:
                    cached[entry["id"]], made = new, True
                else:
                    warnings.append(f"warm-up: no new item for {word}, the earlier one is asked again")
            item = cached.get(entry["id"], item)
        item = {**item, "warmup": entry["id"]}
        if item["kind"] == "fix" and not item.get("en"):   # from before corrections said what they mean
            if entry["id"] not in meanings:
                meanings[entry["id"]], meant = meaning_of(item["right"], llm), True
            item["en"] = meanings[entry["id"]]
        if item["kind"] == "rearrange":
            item["shuffled"] = shuffle_chunks(item["chunks"], f"{date}-{entry['id']}")
        items.append(item)
    if made:
        _save(cache_path, "warmup", cached)
    if meant:
        _save(cache_path, "warmup_meanings", meanings)
    return {"items": items, "waiting": waiting, "warnings": warnings}
