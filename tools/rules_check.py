"""錯字規則共用工具：產生「會被規則找到的例句」、判斷兩個範圍會不會同時套用、照順序套用規則。"""
import csv
import re
try:
    import re._parser as sre_parse          # Python 3.11+
    from re._constants import (LITERAL, NOT_LITERAL, IN, ANY, BRANCH, SUBPATTERN, MAX_REPEAT, MIN_REPEAT,
                               AT, ASSERT, ASSERT_NOT, CATEGORY, RANGE, NEGATE, GROUPREF)
except ImportError:                          # 舊版 Python
    import sre_parse
    from sre_constants import (LITERAL, NOT_LITERAL, IN, ANY, BRANCH, SUBPATTERN, MAX_REPEAT, MIN_REPEAT,
                               AT, ASSERT, ASSERT_NOT, CATEGORY, RANGE, NEGATE, GROUPREF)
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(path=None):
    rows = list(csv.DictReader(open(path or ROOT / "data/asr_fixes.csv", encoding="utf-8-sig")))
    for i, r in enumerate(rows):
        r["_line"] = i + 2                    # CSV 的行號（含標題列）
        r["_id"] = rule_id(r)
    return rows


def rule_id(r):
    """規則代號：適用範圍＋正則（學習紀錄、計數都用這個）。"""
    return f"{(r.get('節目') or '').strip()}｜{(r.get('尋找（Regex）') or '').strip()}"


def scopes(scope):
    return [s.strip() for s in (scope or "").split("、") if s.strip()]


def co_apply(a, b):
    """兩個範圍會不會在同一支影片同時套用。共通跟誰都會；老師可能上任何節目；兩個不同節目不會。"""
    for x in scopes(a):
        for y in scopes(b):
            if x == "共通" or y == "共通" or x == y or x.startswith("老師:") or y.startswith("老師:"):
                return True
    return False


def _gen(items, groups):
    out = ""
    for op, av in items:
        if op == LITERAL:
            out += chr(av)
        elif op == IN:
            lits = [chr(v) for o, v in av if o == LITERAL]
            rng = [v for o, v in av if o == RANGE]
            if any(o == NEGATE for o, _ in av):
                out += "甲"
            elif lits:
                out += lits[0]
            elif rng:
                out += chr(rng[0][0])
            else:
                cat = [v for o, v in av if o == CATEGORY]
                out += "6" if cat and "DIGIT" in str(cat[0]) else " " if cat and "SPACE" in str(cat[0]) else "a"
        elif op == ANY:
            out += "甲"
        elif op == BRANCH:
            out += _gen(av[1][0], groups)
        elif op == SUBPATTERN:
            g, sub = av[0], av[-1]
            s = _gen(sub, groups)
            if g:
                groups[g] = s
            out += s
        elif op in (MAX_REPEAT, MIN_REPEAT):
            lo, _hi, sub = av
            out += _gen(sub, groups) * lo
        elif op == CATEGORY:
            out += "6" if "DIGIT" in str(av) else " " if "SPACE" in str(av) else "a"
        elif op == GROUPREF:
            out += groups.get(av, "")
        elif op == ASSERT:                   # 前後文條件：把要求的字也放進例句
            out += _gen(av[1], groups)
        elif op in (AT, ASSERT_NOT):
            pass
        elif op == NOT_LITERAL:
            out += "甲"
    return out


def samples(pattern):
    """產生幾個會被這條正則找到的例句（每個分支各一個），找不到就回傳空清單。"""
    rx = re.compile(pattern)
    try:
        tree = sre_parse.parse(pattern, rx.flags)
    except Exception:
        return []
    items = list(tree)
    cands = []
    if len(items) == 1 and items[0][0] == BRANCH:
        cands = [_gen(b, {}) for b in items[0][1][1]]
    else:
        cands = [_gen(items, {})]
        for i, (op, av) in enumerate(items):             # 字元集的每個選項也各產一個
            if op == IN:
                for o, v in av:
                    if o == LITERAL:
                        alt = list(items)
                        alt[i] = (LITERAL, v)
                        cands.append(_gen(alt, {}))
            if op == SUBPATTERN and av[-1] and list(av[-1])[0][0] == BRANCH:
                for b in list(av[-1])[0][1][1]:
                    alt = list(items)
                    alt[i] = (SUBPATTERN, (*av[:-1], b))
                    cands.append(_gen(alt, {}))
    out = []
    for c in dict.fromkeys(cands):
        for s in (c, f"今天{c}看看", f"{c}的"):
            if rx.search(s) and s not in out:
                out.append(s)
                break
    return out


def apply(rules, text):
    for r in rules:
        text = re.sub(r["尋找（Regex）"], r["取代為"], text)
    return text
