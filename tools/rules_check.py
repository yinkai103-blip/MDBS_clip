"""錯字規則共用工具：產生「會被規則找到的例句」、判斷兩個範圍會不會同時套用、照順序套用規則。"""
import csv
import re
import sys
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
sys.path.insert(0, str(ROOT / "tools"))


def load(path=None):
    rows = list(csv.DictReader(open(path or ROOT / "data/asr_fixes.csv", encoding="utf-8-sig")))
    for i, r in enumerate(rows):
        r["_line"] = i + 2                    # CSV 的行號（含標題列）
        r["_id"] = rule_id(r)
    return rows


def rule_id(r):
    """規則代號：適用範圍＋正則（學習紀錄、計數都用這個）。"""
    return f"{(r.get('節目') or '').strip()}｜{(r.get('尋找（Regex）') or '').strip()}｜{(r.get('取代為') or '').strip()}"


def scopes(scope):
    return [s.strip() for s in (scope or "").split("、") if s.strip()]


def co_apply(a, b):
    """兩個範圍會不會在同一支影片同時套用。共通跟誰都會；老師可能上任何節目；兩個不同節目不會。"""
    for x in scopes(a):
        for y in scopes(b):
            if x == "共通" or y == "共通" or x == y or x.startswith("老師:") or y.startswith("老師:"):
                return True
    return False


CAP = 60          # 每條規則最多產生幾個例句（避免組合爆炸）
TRUNCATED = False


def _cat(av):
    return ["6"] if "DIGIT" in str(av) else [" "] if "SPACE" in str(av) else ["a"]


def _alts(items, ic):
    """回傳 [(例句, 群組內容)]：每個分支、每個字元集選項、每種大小寫都各產一個（最多 CAP 個）。"""
    res = [("", {})]
    for op, av in items:
        nxt = []
        for base, g in res:
            for piece, g2 in _one(op, av, g, ic):
                nxt.append((base + piece, g2))
                if len(nxt) >= CAP:
                    break
            if len(nxt) >= CAP:
                break
        res = nxt
    return res


def _one(op, av, g, ic):
    if op == LITERAL:
        c = chr(av)
        return [(x, g) for x in dict.fromkeys([c, c.upper(), c.lower()] if ic else [c])]
    if op == NOT_LITERAL or op == ANY:
        return [("甲", g)]
    if op == IN:
        if any(o == NEGATE for o, _ in av):
            return [("甲", g)]
        out = []
        for o, v in av:
            if o == LITERAL:
                c = chr(v)
                out += [c, c.upper(), c.lower()] if ic else [c]
            elif o == RANGE:
                for c in (chr(v[0]), chr((v[0] + v[1]) // 2), chr(v[1])):
                    out += [c, c.upper(), c.lower()] if ic else [c]
            elif o == CATEGORY:
                out += _cat(v)
        return [(x, g) for x in dict.fromkeys(out)] or [("a", g)]
    if op == CATEGORY:
        return [(x, g) for x in _cat(av)]
    if op == BRANCH:
        out = []
        for b in av[1]:
            out += [(x, {**g, **g2}) for x, g2 in _alts(list(b), ic)]
        return out
    if op == SUBPATTERN:
        gid, sub = av[0], av[-1]
        flags = av[1] if len(av) > 2 else 0
        out = []
        for x, g2 in _alts(list(sub), ic or bool(flags & re.IGNORECASE)):
            g3 = {**g, **g2}
            if gid:
                g3[gid] = x
            out.append((x, g3))
        return out
    if op in (MAX_REPEAT, MIN_REPEAT):
        lo, hi, sub = av
        counts = list(range(lo, min(hi, lo + 6) + 1))      # 最少次數起，連續試到多 6 次（可省略的會有 0 次）
        if hi < 50 and hi not in counts:
            counts.append(hi)                               # 有上限的也試最大次數
        one = _alts(list(sub), ic)
        out = []
        for n in counts:                                    # 先：每個分支各自重複 n 次（每種長度都有代表）
            out += [(x * n, {**g, **g2}) for x, g2 in one]
        for n in counts:                                    # 再：每次重複選不同分支的混合組合
            if n < 2 or len(one) < 2:
                continue
            res = [("", g)]
            for _ in range(n):
                res = [(a + b, {**ga, **gb}) for a, ga in res for b, gb in one][:CAP]
            out += res
        return list({x: (x, gg) for x, gg in out}.values())[:CAP * 3]
    if op == GROUPREF:
        return [(g.get(av, ""), g)]
    if op == ASSERT:                     # 前後文條件：要求的字可能由後面接著的部分提供，兩種都試
        return [("", g)] + [(x, g) for x, _ in _alts(list(av[1]), ic)]
    return [("", g)]                     # AT、ASSERT_NOT 等


def samples(pattern):
    """產生會被這條正則找到的例句（每個分支、每種大小寫各一個，最多 CAP 個）。產不出來就回傳空清單。"""
    rx = re.compile(pattern)
    try:
        tree = sre_parse.parse(pattern, rx.flags)
    except Exception:
        return []
    ic = bool(rx.flags & re.IGNORECASE)
    out = []
    global TRUNCATED
    alts = _alts(list(tree), False)                         # 先不變大小寫：每個分支都有代表
    if ic:
        alts += _alts(list(tree), True)                     # 再加大小寫變形
    TRUNCATED = len(alts) >= CAP
    for c, _ in alts:
        for s in (c, f"今天{c}看看", f"{c}的"):
            if s and rx.search(s):
                if s not in out:
                    out.append(s)
                break
    return out


def real_lines():
    """陷阱句（去掉範圍標記和期待結果）＋校對好的字幕的每一行。"""
    out = []
    tp = ROOT / "data/corpus/陷阱句.txt"
    if tp.exists():
        for l in tp.read_text(encoding="utf-8-sig").splitlines():
            l = l.strip()
            if l and not l.startswith("#"):
                l = re.sub(r"^\[[^\]]+\]\s*", "", l).split("=>")[0].strip()
                out.append(l)
    for p in (ROOT / "data/corpus").glob("*.srt"):
        out += [l.strip() for l in p.read_text(encoding="utf-8-sig").splitlines()
                if l.strip() and not l.strip().isdigit() and "-->" not in l]
    return list(dict.fromkeys(out))


def combos(rules):
    """實際會一起套用的規則組合：[(名稱, 規則池)]。"""
    return [(n, p) for n, _, _, p in combos_detail(rules)]


def combos_detail(rules):
    """[(名稱, 節目, 老師們, 規則池)]：每個節目 ×（不選老師、選 1 位、任兩位）。"""
    from dbsync import applies
    from itertools import combinations
    auto = [r for r in rules if r["處理方式"] == "auto"]
    shows = [r["節目"] for r in csv.DictReader(open(ROOT / "data/programs.csv", encoding="utf-8-sig"))]
    teachers = sorted({x[3:] for r in auto for x in scopes(r["節目"]) if x.startswith("老師:")})
    picks = [()] + [(t,) for t in teachers] + list(combinations(teachers, 2))
    return [(sh + ("＋" + "、".join(t) if t else ""), sh, t, [r for r in auto if applies(r["節目"], sh, t)])
            for sh in shows for t in picks]


def apply(rules, text):
    for r in rules:
        text = re.sub(r["尋找（Regex）"], r["取代為"], text)
    return text
