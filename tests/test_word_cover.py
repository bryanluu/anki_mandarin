"""Offline tests for words that need no card. Run: python tests/test_word_cover.py"""
import csv
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "study"))
import ai_lesson as a  # noqa: E402
from export import analyze_hsk  # noqa: E402
from openpyxl import Workbook, load_workbook  # noqa: E402
from utils import word_cover as wc  # noqa: E402


def test_covered_words_count_only_with_their_card():
    known = wc.with_covered(["爬山", "不但......而且......", "地,的,得"])
    assert {"爬", "不但", "地", "爬山"} <= set(known) and "伞" not in known
    assert "伞" in wc.with_covered(["雨伞"]) and "前天" in wc.with_covered([])
    assert "付" in wc.with_covered(["付款"]) and "付" not in wc.with_covered([])   # 付 is taught by 付钱/付款 (AM-174)


def test_the_file_is_consistent():
    covered, known = wc.load()
    assert not set(covered) & known and all(isinstance(c, list) and c for c in covered.values())
    words = json.loads(wc.PATH.read_text(encoding="utf-8"))["known"]
    assert len(words) == len(set(words))


def test_the_planner_leaves_them_out():
    words = [{"word": w, "pinyin": "x", "pos": ["verb"]} for w in ("爬", "前天", "关注")]
    section = a.Section("X-L01-T1", 1, 1, "", "", {}, words)
    assert [w["word"] for w in a.select_day([section], set(), wc.with_covered(["爬山"])).new_words] == ["关注"]
    assert len(a.select_day([section], set(), ["爬山"]).new_words) == 3


def test_the_analyzer_reads_the_new_list():
    with tempfile.TemporaryDirectory() as d:
        export, master, result = Path(d, "cards.csv"), Path(d, "list.xlsx"), Path(d, "out.xlsx")
        with export.open("w", encoding="utf-8", newline="") as f:
            rows = csv.writer(f)
            rows.writerow(["Front", "Card_Type", "Interval_Days", "Ease_Percent"])
            rows.writerows([["爬山", "Review", 40, 250], ["后天", "Review", 40, 250]])
        book = Workbook()
        book.active.title = "HSK3"
        for row in (["No", "Chinese", "Pinyin", "English", "POS"], [1, "爬", "pá", "", "动"], [2, "前天", "", "", ""],
                    [3, "关注", "", "", ""], [4, "后天", "", "", ""]):
            book.active.append(row)
        book.save(master)
        analyze_hsk.main([export], master, result)
        assert list(load_workbook(result)["Summary"].iter_rows(min_row=2, values_only=True))[0] == ("HSK3", 2, 0, 0, 1, 1, 4)
        got = {r[1]: (r[4] or "", r[5]) for r in load_workbook(result)["HSK3"].iter_rows(min_row=2, values_only=True)}
    assert got == {"爬": ("爬山", "Mature/solid"), "前天": ("", "No card needed"),
                   "关注": ("", "Not yet learned / not in export"), "后天": ("后天", "Mature/solid")}


def test_the_master_list_is_complete():
    book = load_workbook(analyze_hsk.DATA_DIR / "reference" / "HSK30_3_4_wordlist.xlsx", read_only=True)
    for sheet, count in (("HSK3", 500), ("HSK4", 1000)):
        rows = list(book[sheet].iter_rows(min_row=2, values_only=True))
        assert len(rows) == count and all(r[1] and r[2] and r[3] and not r[1][-1].isdigit() for r in rows)


if __name__ == "__main__":
    tests = [t for t in list(globals()) if t.startswith("test_")]
    for t in tests:
        globals()[t]()
    print(f"{len(tests)} passed")
