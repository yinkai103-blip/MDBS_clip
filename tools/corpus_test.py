"""誤傷測試（端到端）：照工作室的實際順序，把每個「節目＋老師」組合會套用的 auto 規則整套套用，
檢查陷阱句和校對好的字幕。

用法：python3 tools/corpus_test.py
陷阱句（data/corpus/陷阱句.txt）一行一句：
  原句                          → 每個節目、每種老師組合套用後都要完全不變
  原句 => 期待結果               → 每個組合套用後都要等於期待結果
  [節目] 原句                    → 只測這個節目（會跑這個節目的所有老師組合）
  [節目＋老師:甲＋老師:乙] 原句   → 只測這個節目、選了這些老師的組合
  [老師:甲] 原句                 → 測所有選了這位老師的組合
輸出不對時，列出每一步是哪一行規則改了什麼。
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


def trace(pool, text):
    steps = []
    for r in pool:
        new = re.sub(r["尋找（Regex）"], r["取代為"], text)
        if new != text:
            steps.append(f"第 {r['_line']} 行「{r['尋找（Regex）']}→{r['取代為']}」（{r['節目']}）：{text} → {new}")
            text = new
    return text, steps


def parse_scope(tag):
    show, teachers = "", []
    for part in (x.strip() for x in tag.split("＋")):
        if part.startswith("老師:"):
            teachers.append(part[3:].strip())
        elif part:
            show = part
    return show, teachers


def main():
    rules = R.load()
    auto = [r for r in rules if r["處理方式"] == "auto"]
    combos = R.combos_detail(rules)          # [(名稱, 節目, 老師們, 規則池)]
    bad, cases = 0, 0
    seen = set()

    def run(where, src, want, pools):
        nonlocal bad
        for name, pool in pools:
            got, steps = trace(pool, src)
            if got != want and (src, got) not in seen:
                seen.add((src, got))
                bad += 1
                print(f"⚠ {where}（{name}）｜「{src}」應該是「{want}」，實際變成「{got}」")
                for s in steps:
                    print(f"    ・{s}")

    tp = CORPUS / "陷阱句.txt"
    if tp.exists():
        for no, line in enumerate(tp.read_text(encoding="utf-8-sig").splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            m = re.match(r"\[([^\]]+)\]\s*(.+)", line)
            tag, text = (m.group(1), m.group(2)) if m else ("", line)
            src, want = (x.strip() for x in text.split("=>", 1)) if "=>" in text else (text, text)
            show, teachers = parse_scope(tag)
            pools = [(n, p) for n, sh, ts, p in combos
                     if (not show or sh == show) and all(t in ts for t in teachers)]
            if teachers and not any(teachers == list(ts) or set(teachers) <= set(ts) for _, _, ts, _ in combos):
                pools = [(f"{show or '共通'}＋{'、'.join(teachers)}",
                          [r for r in auto if applies(r["節目"], show, tuple(teachers))])]
            if not pools:                       # 標記寫錯（例如節目名打錯）：這句一次都沒測到，要報錯
                bad += 1
                print(f"✘ 陷阱句.txt 第 {no} 行：標記「[{tag}]」對不到任何節目或老師組合，這句沒有被測到（請檢查節目名、老師名）")
                continue
            cases += 1
            run("陷阱句", src, want, pools)
    srts = sorted(CORPUS.glob("*.srt"))
    for srt in srts:
        meta = srt.with_suffix(".json")
        info = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}
        show = info.get("show") or srt.stem.split("_")[0]
        teachers = tuple(info.get("teachers") or ())
        pool = [r for r in auto if applies(r["節目"], show, teachers)]
        for line in srt_lines(srt):
            run(srt.name, line, line, [(show + ("＋" + "、".join(teachers) if teachers else ""), pool)])
    print(f"誤傷測試：陷阱句 {cases} 句、校對好的字幕 {len(srts)} 支，{bad} 處不符"
          + ("（正常）" if not bad else "（請把這些規則改成 confirm，或修正則避開這些句子）"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
