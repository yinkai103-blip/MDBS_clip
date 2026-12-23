"""誤傷測試：拿 data/corpus 裡校對好的字幕跑一次 auto 規則，列出會被改動的句子（正常應該是 0）。

用法：python3 tools/corpus_test.py
"""
import csv, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dbsync import applies  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
rules = [r for r in csv.DictReader(open(ROOT / "data/asr_fixes.csv", encoding="utf-8-sig")) if r["處理方式"] == "auto"]
bad = 0
for srt in sorted((ROOT / "data/corpus").glob("*.srt")):
    show = srt.stem.split("_")[0]
    meta = srt.with_suffix(".json")
    teachers = []
    if meta.exists():
        import json
        teachers = json.loads(meta.read_text(encoding="utf-8")).get("teachers") or []
    lines = [l for l in srt.read_text(encoding="utf-8-sig").splitlines() if l.strip() and not l.strip().isdigit() and "-->" not in l]
    for r in rules:
        if not applies(r["節目"], show, teachers):
            continue
        rx = re.compile(r["尋找（Regex）"])
        for l in lines:
            new = rx.sub(r["取代為"], l)
            if new != l:
                bad += 1
                print(f"⚠ {srt.name}｜規則「{r['尋找（Regex）']}→{r['取代為']}」會把「{l}」改成「{new}」")
print(f"誤傷測試：{len(list((ROOT / 'data/corpus').glob('*.srt')))} 支字幕，{bad} 處會被改動" + ("（正常）" if not bad else "（請把這些規則改成 confirm 或修正則）"))
sys.exit(1 if bad else 0)
