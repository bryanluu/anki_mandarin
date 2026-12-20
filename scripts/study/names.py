"""Proper nouns, which the app shows in grey because they are not study material.

The textbook has a fixed cast, and Qwen uses it too. Names you look up are added: Qwen writes their
pinyin with a capital (Lǐ Wén). Job titles and other words that can stand for a speaker are not names.
"""
import json
import re
from pathlib import Path

CAST = ["白家月", "陈天中", "李文", "刘明", "王一雪", "王一飞", "安妮", "杨同乐", "刘小雪", "家月"]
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
GUARDS = {"李文": r"(?<!行)李文", "家月": r"(?<!每)家月"}    # 行李文件
CJK = re.compile(r"[\u4e00-\u9fff]{2,}")

_looked_up = set()
_pattern = None


def is_name(word, pinyin):
    """A looked-up word is a name if its pinyin starts with a capital."""
    return bool(CJK.fullmatch(word)) and pinyin[:1].isupper()


def add(word, pinyin):
    """Remember a looked-up word if it is a name. Returns True if it was not known yet."""
    global _pattern
    if not is_name(word, pinyin) or word in _looked_up:
        return False
    _looked_up.add(word)
    _pattern = None
    return True


def load(logs_dir):
    """Names looked up in earlier lessons."""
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
    if _pattern is None:
        words = sorted({*CAST, *PLACES, *_looked_up}, key=lambda w: (-len(w), w))
        _pattern = re.compile("|".join([*(GUARDS.get(w, w) for w in words), *PATTERNS]))
    return _pattern
