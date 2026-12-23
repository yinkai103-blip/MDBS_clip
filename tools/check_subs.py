#!/usr/bin/env python3
"""財商名人堂字幕檢查。
用法: python3 tools/check_subs.py 字幕.srt --show 明燈奇案 [--fix 輸出.srt]
--show 可用：明燈奇案、教主有約、股海戰神、女人邦 幫女人（共通規則一律套用）
--fix 只套用 auto 規則；confirm 規則與排版問題只回報。
只處理文字行，跳過序號行與時間碼行。"""
import csv, re, sys, pathlib

MAX_CHARS, MIN_SEC = 15, 0.8
TC = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)")

def sec(h, m, s, ms): return int(h)*3600 + int(m)*60 + int(s) + int(ms)/1000

args = sys.argv[1:]
if not args or args[0].startswith("--"): sys.exit(__doc__)
def opt(name): return args[args.index(name)+1] if name in args else None
src, show, out = pathlib.Path(args[0]), opt("--show"), opt("--fix")

here = pathlib.Path(__file__).parent
sys.path.insert(0, str(here.resolve()))
import paths  # noqa: E402
import numfmt  # noqa: E402
rules = [r for r in csv.DictReader(open(paths.DATA/"asr_fixes.csv", encoding="utf-8-sig"))
         if r["節目"] == "共通" or r["節目"] == show]
for r in rules: r["re"] = re.compile(r["尋找（Regex）"])

lines = src.read_text(encoding="utf-8-sig").splitlines()
issues = 0
def report(n, tag, msg, text):
    global issues; issues += 1
    print(f"第{n}行 [{tag}] {msg}: {text}")

for i, line in enumerate(lines):
    n, s = i + 1, line.strip()
    if not s or s.isdigit(): continue
    m = TC.search(s)
    if m:
        d = sec(*m.groups()[4:]) - sec(*m.groups()[:4])
        if d < MIN_SEC: report(n, "排版", f"顯示 {d:.2f} 秒，少於 {MIN_SEC} 秒", s)
        continue
    for r in rules:
        if r["re"].search(line):
            tag = "自動" if r["處理方式"] == "auto" else "待確認"
            note = f"（{r['說明']}）" if r["說明"] else ""
            m = r["re"].search(line)
            found, fix = m.group(0), m.expand(r["取代為"])      # 用比對結果展開，前後文條件才不會失效
            if found == fix: continue  # 已是正確寫法
            report(n, tag, f"{found} → {fix}{note}", line.strip())
            if out and r["處理方式"] == "auto":
                line = r["re"].sub(r["取代為"], line)
    for _, _, found, fix in numfmt.suggest(line):
        report(n, "待確認", f"{found} → {fix}（數字寫法）", line.strip())
    if out: line = re.sub(r"[，。、；]+$", "", line)
    elif re.search(r"[，。、；]$", line): report(n, "排版", "句尾多餘標點", line.strip())
    if len(line.strip()) > MAX_CHARS: report(n, "排版", f"{len(line.strip())} 字，超過 {MAX_CHARS} 字", line.strip())
    lines[i] = line

print(f"共 {issues} 處（節目：{show or '只套共通'}）")
if out:
    pathlib.Path(out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"已寫出 {out}（只改自動項目與句尾標點）")
