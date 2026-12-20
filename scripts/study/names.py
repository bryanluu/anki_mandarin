"""Proper nouns, which the app shows in grey because they are not study material.

The textbook has a fixed cast, and Qwen uses it too. Qwen also lists the names in everything it writes
(`asking`), which are kept in data/names.json, and names you look up are added: their pinyin has a
capital (Lǐ Wén). Job titles and other words that can stand for a speaker are not names.
"""
import json
import re
import threading
from pathlib import Path

from lesson_text import write_json

CAST = ["白家月", "陈天中", "李文", "刘明", "王一雪", "王一飞", "安妮", "杨同乐", "刘小雪", "家月",
        "马克", "大卫", "安娜", "小夏", "小雨", "小林", "孙月", "王静", "李进"]  # from the old 4B book
PLACES = ["中国", "美国", "英国", "法国", "德国", "日本", "韩国", "泰国", "越南", "加拿大", "俄罗斯", "澳大利亚", "亚洲", "欧洲", "非洲",
          "北京", "上海", "广州", "深圳", "天津", "重庆", "南京", "杭州", "苏州", "成都", "西安", "武汉", "青岛", "大连", "哈尔滨", "昆明",
          "桂林", "香港", "澳门", "台湾", "西藏", "新疆", "四川", "云南", "贵州", "广东", "长城", "故宫", "长江", "黄河", "泰山", "西湖",
          "天安门", "颐和园"]
SURNAME = "王李张刘陈杨赵吴孙郭白"
PATTERNS = [
    r"(?<![今明昨前后每半一两几])天中(?![午国文])",             # 天中 alone, but not in 今天中午
    rf"[{SURNAME}](?=老师|先生|女士|小姐|经理|医生|同学|阿姨|叔叔|教授|校长)",  # 王老师: only the name is grey
    rf"(?<![\u4e00-\u9fff])[小老][{SURNAME}](?=[，。！？、：\s]|$)",      # 小李, 老王 when it stands apart
]
GUARDS = {"李文": r"(?<!行)李文", "家月": r"(?<!每)家月",     # 行李文件
          "小雨": r"(?<![下有场阵是])小雨(?![天衣伞])", "小林": r"(?<![片个])小林", "大卫": r"大卫(?!生)"}
CJK = re.compile(r"[\u4e00-\u9fff]{2,}")

TITLES = re.compile(r"(老师|先生|女士|小姐|经理|医生|同学|阿姨|叔叔|教授|校长)$")
REQUEST = """

Also add one more key to the top level of the JSON object: "names", an object with every proper noun (names of people, cities, countries, sights, schools, companies) in your Chinese sentences and its pinyin with capitals, such as {"赵小云": "Zhào Xiǎoyún"}. Leave out ordinary words and job titles. Use {} if there are none."""

_looked_up = set()
_pattern = None
_lock = threading.Lock()  # the lesson is written in one thread while another one shows it


def is_name(word, pinyin):
    """A looked-up word is a name if its pinyin starts with a capital."""
    return bool(CJK.fullmatch(word)) and pinyin[:1].isupper()


def add(word, pinyin):
    """Remember a looked-up word if it is a name. Returns True if it was not known yet."""
    global _pattern
    if not is_name(word, pinyin):
        return False
    with _lock:
        if word in _looked_up:
            return False
        _looked_up.add(word)
        _pattern = None
    return True


def written(reply, vocabulary=()):
    """{name: pinyin} from the "names" in Qwen's reply, which are checked: each must be in what it wrote,
    and must not be a word to study."""
    listed = reply.get("names") if isinstance(reply, dict) else None
    if not isinstance(listed, dict):
        return {}
    text = json.dumps({k: v for k, v in reply.items() if k != "names"}, ensure_ascii=False)
    found = {}
    for word, pinyin in listed.items():
        if not isinstance(pinyin, str):
            continue
        word, pinyin = TITLES.sub("", word.strip()), pinyin.strip()
        if len(word) <= 8 and is_name(word, pinyin) and word in text and not any(word in v for v in vocabulary):
            found[word] = pinyin
    return found


def asking(llm, path, vocabulary=()):
    """`llm`, but every prompt also asks for the names in the reply. They are kept in the file at `path`.
    `asking(...).plain` is the original, for prompts that write no Chinese."""
    def ask(prompt, *args, **kw):
        reply = llm(prompt + REQUEST, *args, **kw)
        found = written(reply, vocabulary)
        if isinstance(reply, dict):
            reply.pop("names", None)
        new = {word: pinyin for word, pinyin in found.items() if add(word, pinyin)}
        if new:
            try:
                write_json(path, {**_read(path), **new})
            except OSError:
                pass  # still grey today
        return reply
    ask.plain = llm
    return ask


def _read(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load(logs_dir, path=None):
    """Names looked up in earlier lessons, and those Qwen wrote (in the file at `path`)."""
    for word, pinyin in (_read(path) if path else {}).items():
        if isinstance(pinyin, str):
            add(word, pinyin)
    for path in sorted(Path(logs_dir).glob("*.json")):
        try:
            runs = json.loads(path.read_text(encoding="utf-8"))["runs"]
            for found in (f for run in runs for f in run.get("lookups", [])):
                add(found["word"], found["pinyin"])
        except (OSError, ValueError, KeyError, TypeError):
            continue  # a broken log only costs some grey


def pattern():
    """Matches every known name, longer ones first."""
    global _pattern
    with _lock:
        if _pattern is None:
            words = sorted({*CAST, *PLACES, *_looked_up}, key=lambda w: (-len(w), w))
            _pattern = re.compile("|".join([*(GUARDS.get(w, w) for w in words), *PATTERNS]))
        return _pattern
