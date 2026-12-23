"""規則衝突檢查：找出互相打架、會疊加出怪結果的錯字規則。

用法：python3 tools/rules_lint.py        （有「錯誤」時結束碼是 1）
檢查：
  錯誤：正則寫錯；同一範圍同一個正則有兩列；兩條會同時套用的 auto 規則改到同一段字、結果不同。
  注意：照實際順序套用全部 auto 規則後，結果和只套這一條不同（疊加效果，給人看一下）；
        規則的「取代為」又會被別的規則改掉（連鎖）。
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rules_check as R  # noqa: E402


def main():
    rules = R.load()
    errors, notes = [], []
    ok = []
    for r in rules:
        try:
            re.compile(r["尋找（Regex）"])
        except re.error as e:
            errors.append(f"第 {r['_line']} 行：正則寫錯「{r['尋找（Regex）']}」（{e}）")
            continue
        try:
            re.sub(r["尋找（Regex）"], r["取代為"], "")       # 「取代為」裡的 \1、\g<名字> 要對得上正則的群組
        except (re.error, IndexError) as e:
            errors.append(f"第 {r['_line']} 行：「取代為」寫錯「{r['取代為']}」（{e}），工作室套用時會出錯")
            continue
        ok.append(r)
    seen = {}
    for r in ok:
        k = (r["節目"].strip(), r["尋找（Regex）"].strip())     # 和同步用的鍵一致：範圍＋正則
        if k in seen:
            same = seen[k]["取代為"] == r["取代為"]
            errors.append(f"第 {seen[k]['_line']}、{r['_line']} 行：同一範圍、同一個正則出現兩次" + ("" if same else f"，取代結果還不同（{seen[k]['取代為']}／{r['取代為']}）"))
        seen.setdefault(k, r)
    real = R.real_lines()                 # 陷阱句＋校對好的字幕，也拿來當例句
    combos = R.combos(ok)                 # 實際可能同時選到的「節目＋老師」組合
    auto = [r for r in ok if r["處理方式"] == "auto"]
    pairs = set()                       # 已經報過的兩條規則，不重複報
    for a in ok:
        try:
            gen = R.samples(a["尋找（Regex）"])
        except Exception as e:                 # 單條規則產例句失敗，報行號，其他規則照樣檢查
            notes.append(f"第 {a['_line']} 行「{a['尋找（Regex）']}」：產生例句時出錯（{type(e).__name__}），請加測句")
            gen = []
        if R.TRUNCATED:
            notes.append(f"第 {a['_line']} 行「{a['尋找（Regex）']}」：例句超過 {R.CAP} 個，只測了前 {R.CAP} 個（覆蓋截斷）")
        if not gen:
            notes.append(f"第 {a['_line']} 行「{a['尋找（Regex）']}」：產不出例句（生成覆蓋不足），只能靠陷阱句和字幕檢查，請加一句會命中的測句")
        for text in gen + [l for l in real if re.search(a["尋找（Regex）"], l)]:
            ma = re.search(a["尋找（Regex）"], text)
            fa = ma.expand(a["取代為"])
            for b in auto:
                if b is a or not R.co_apply(a["節目"], b["節目"]) or (a["_line"], b["_line"]) in pairs:
                    continue
                for mb in re.finditer(b["尋找（Regex）"], text):
                    if mb.start() < ma.end() and ma.start() < mb.end():
                        fb = text[:mb.start()] + mb.expand(b["取代為"]) + text[mb.end():]
                        want = text[:ma.start()] + fa + text[ma.end():]
                        if fb != want and mb.group(0) != mb.expand(b["取代為"]):
                            msg = (f"第 {a['_line']} 行「{a['尋找（Regex）']}→{a['取代為']}」和第 {b['_line']} 行「{b['尋找（Regex）']}→{b['取代為']}」"
                                   f"都會改「{text}」，結果不同：「{want}」／「{fb}」")
                            pairs.update({(a["_line"], b["_line"]), (b["_line"], a["_line"])})
                            (errors if a["處理方式"] == "auto" else notes).append(msg + ("" if a["處理方式"] == "auto" else "（前者是 confirm，提示時要留意）"))
            if a["處理方式"] == "auto":
                alone = re.sub(a["尋找（Regex）"], a["取代為"], text)
                diff = {}
                for name, pool in combos:
                    if a in pool:
                        stacked = R.apply(pool, text)
                        if stacked != alone:
                            diff.setdefault(stacked, []).append(name)
                for stacked, names in diff.items():
                    where = "所有節目" if len(names) == len([c for c in combos if a in c[1]]) else "、".join(names)
                    notes.append(f"第 {a['_line']} 行「{a['尋找（Regex）']}」（{where}）：「{text}」只套這條→「{alone}」，照工作室順序全部套→「{stacked}」")
            rep = fa
            for b in auto:
                if b is not a and R.co_apply(a["節目"], b["節目"]) and re.search(b["尋找（Regex）"], rep) and re.sub(b["尋找（Regex）"], b["取代為"], rep) != rep:
                    notes.append(f"第 {a['_line']} 行改出來的「{rep}」又會被第 {b['_line']} 行「{b['尋找（Regex）']}」改掉（連鎖）")
    errors, notes = list(dict.fromkeys(errors)), list(dict.fromkeys(notes))
    for e in errors:
        print("✘ 錯誤：" + e)
    for n in notes:
        print("△ 注意：" + n)
    print(f"規則衝突檢查：{len(rules)} 條規則，{len(errors)} 個錯誤、{len(notes)} 個注意" + ("（正常）" if not errors else ""))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
