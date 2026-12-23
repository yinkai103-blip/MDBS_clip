"""誤傷測試：拿「陷阱句」和 data/corpus 裡校對好的字幕跑一次 auto 規則，列出會被改動的句子（正常應該是 0）。

用法：python3 tools/corpus_test.py
- 陷阱句（data/corpus/陷阱句.txt）：一句都不能被改。開頭寫 [節目] 或 [老師:名字] 只測那個範圍，沒寫就測全部規則。
- 校對好的字幕：只測該影片的節目＋老師會套用的規則。
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rules_check as R  # noqa: E402
from dbsync import applies  # noqa: E402

CORPUS = R.ROOT / "data/corpus"


def srt_lines(p):
    return [l.strip() for l in p.read_text(encoding="utf-8-sig").splitlines()
            if l.strip() and not l.strip().isdigit() and "-->" not in l]


def main():
    rules = [r for r in R.load() if r["處理方式"] == "auto"]
    combos = R.combos(R.load())
    bad = 0

    def check(where, line, pool):
        nonlocal bad
        for r in pool:
            new = re.sub(r["尋找（Regex）"], r["取代為"], line)
            if new != line:
                bad += 1
                print(f"⚠ {where}｜第 {r['_line']} 行規則「{r['尋找（Regex）']}→{r['取代為']}」（{r['節目']}）會把「{line}」改成「{new}」")

    traps = 0
    tp = CORPUS / "陷阱句.txt"
    if tp.exists():
        for line in tp.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            m = re.match(r"\[([^\]]+)\]\s*(.+)", line)
            scope, text = (m.group(1), m.group(2)) if m else ("", line)
            if scope.startswith("老師:"):
                pool = [r for r in rules if applies(r["節目"], "", (scope[3:],))]
            elif scope:
                pool = [r for r in rules if applies(r["節目"], scope)]
            else:
                pool = rules
            traps += 1
            if "=>" in text:                     # 期待結果：照工作室順序套用全部規則
                src, want = (x.strip() for x in text.split("=>", 1))
                got = R.apply(pool, src)
                if got != want:
                    bad += 1
                    print(f"⚠ 期待結果｜「{src}」應該變成「{want}」，實際變成「{got}」")
            else:
                check("陷阱句", text, pool)
                for name, cpool in combos:      # 端到端：照工作室順序套用每個實際組合，整句都不能變
                    if scope and not any(r in pool for r in cpool):
                        continue
                    use = [r for r in cpool if r in pool] if scope else cpool
                    got = R.apply(use, text)
                    if got != text and not any(re.sub(r["尋找（Regex）"], r["取代為"], text) != text for r in use):
                        bad += 1
                        print(f"⚠ 端到端（{name}）｜「{text}」單條都不改，但照順序全部套用後變成「{got}」")
    srts = sorted(CORPUS.glob("*.srt"))
    for srt in srts:
        meta = srt.with_suffix(".json")
        info = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}
        show = info.get("show") or srt.stem.split("_")[0]
        teachers = tuple(info.get("teachers") or ())
        pool = [r for r in rules if applies(r["節目"], show, teachers)]
        for line in srt_lines(srt):
            check(srt.name, line, pool)
            got = R.apply(pool, line)               # 端到端：照工作室順序全部套用
            if got != line and not any(re.sub(r["尋找（Regex）"], r["取代為"], line) != line for r in pool):
                bad += 1
                print(f"⚠ 端到端｜{srt.name}「{line}」照順序全部套用後變成「{got}」")
    print(f"誤傷測試：陷阱句 {traps} 句、校對好的字幕 {len(srts)} 支，{bad} 處會被改動"
          + ("（正常）" if not bad else "（請把這些規則改成 confirm，或修正則避開這些句子）"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
