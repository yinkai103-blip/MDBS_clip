"""學習紀錄統計：照規則算出「可以收成待確認」和「可以升級自動改」的候選（詞庫管理員每週用）。

用法：python3 tools/learn_stats.py [紀錄資料夾…]    （沒給就讀 data/learned）
門檻（使用者 2026-12-23 決定）：
  收成 confirm：同一組「錯字→正確」在 2 支以上不同影片、不同天出現。
  升級 auto：同一條規則（範圍＋正則）在 5 支不同影片被接受；中間有一次略過就歸零。
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NEW_MIN, AUTO_MIN = 2, 5


def main(dirs):
    dirs = [Path(d) for d in dirs] or [ROOT / "data/learned"]
    files = [f for d in dirs for f in d.rglob("*") if f.is_file()]
    # 1) 新詞候選：影片紀錄裡的 from→to
    pairs = defaultdict(dict)                       # (from,to) → {影片: (日期, 節目, 老師, 上下文)}
    for f in files:
        if f.name.startswith("影片_") and f.suffix == ".json":
            j = json.loads(f.read_text(encoding="utf-8"))
            for c in j.get("changes") or []:
                pairs[(c["from"], c["to"])][j.get("video") or f.name] = (
                    (j.get("at") or "")[:10], j.get("show") or "", tuple(j.get("teachers") or ()), c.get("context", ""))
    rules = list(csv.DictReader(open(ROOT / "data/asr_fixes.csv", encoding="utf-8-sig")))
    known = {(r["尋找（Regex）"], r["取代為"]) for r in rules}
    print("## 可以收成「要人確認」的新詞（2 支以上不同影片、不同天）")
    n = 0
    for (a, b), vids in sorted(pairs.items(), key=lambda x: -len(x[1])):
        days = {v[0] for v in vids.values()}
        if len(vids) < NEW_MIN or len(days) < NEW_MIN or (a, b) in known:
            continue
        shows = sorted({v[1] for v in vids.values()})
        teach = sorted({t for v in vids.values() for t in v[2]})
        n += 1
        print(f"- 「{a}」→「{b}」：{len(vids)} 支影片、{len(days)} 天｜節目：{'、'.join(shows)}｜老師：{'、'.join(teach) or '無'}"
              f"｜例：{next(iter(vids.values()))[3]}")
    print(f"（共 {n} 組）\n")
    # 2) 升級候選：檢查紀錄的接受／略過，依時間排序後計數
    evs = []
    for f in files:
        if f.name.startswith("檢查紀錄_") and f.suffix == ".jsonl":
            for line in f.read_text(encoding="utf-8").splitlines():
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("kind") in ("accept", "skip") and e.get("rule"):
                    evs.append(e)
    evs = list({json.dumps(e, sort_keys=True): e for e in evs}.values())
    evs.sort(key=lambda e: e.get("at") or "")
    state = defaultdict(lambda: {"vids": set(), "shows": set(), "teachers": set(), "skips": 0})
    for e in evs:
        s = state[e["rule"]]
        if e["kind"] == "skip":
            s["skips"] += 1
            s["vids"], s["shows"], s["teachers"] = set(), set(), set()
            s["last_skip"] = e.get("near") or e.get("found")
        else:
            s["vids"].add(e.get("video") or e.get("name"))
            s["shows"].add(e.get("show") or "")
            s["teachers"].update(e.get("teachers") or [])
    mode = {f"{r['節目'].strip()}｜{r['尋找（Regex）'].strip()}｜{r['取代為'].strip()}": r["處理方式"] for r in rules}
    print(f"## confirm 規則的累計（兩項都 ✔ 才能提升級 auto；正則、取代為、範圍任一改動就重新計數）")
    for rid, s in sorted(state.items(), key=lambda x: -len(x[1]["vids"])):
        if mode.get(rid) != "confirm":
            continue
        count_ok = len(s["vids"]) >= AUTO_MIN
        scope = rid.split("｜")[0]
        if scope == "共通":                     # 共通：要在 2 個以上節目被接受（選到的老師不代表真的是他講的）
            scope_ok, why = len(s["shows"]) >= 2, f"出現在 {len(s['shows'])} 個節目，共通要 2 個以上"
        elif scope.startswith("老師:"):
            scope_ok, why = True, "老師範圍：每次都有選到這位老師"
        else:
            scope_ok, why = True, "節目範圍"
        print(f"- {rid}｜{'✔' if count_ok else '…'} 滿 {AUTO_MIN} 支（{len(s['vids'])}／{AUTO_MIN}）"
              f"｜{'✔' if scope_ok else '✘'} 範圍已驗證（{why}）｜略過 {s['skips']} 次"
              + (f"，最近略過的句子：{s.get('last_skip')}（請加進陷阱句）" if s["skips"] else ""))
    print()
    print("## 新來賓（待確認名字）")
    for f in files:
        if f.name.startswith("檢查紀錄_"):
            for line in f.read_text(encoding="utf-8").splitlines():
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("kind") == "guest":
                    print(f"- {e.get('found')}（{e.get('show')}，{(e.get('at') or '')[:10]}）")


if __name__ == "__main__":
    main(sys.argv[1:])
