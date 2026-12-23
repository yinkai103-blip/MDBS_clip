"""字幕準確度量測：每 100 字要改幾個字（照 docs/AI協作討論.md Codex 第 5 輪的方法）。

用法：python3 tools/measure.py [學習紀錄資料夾 ...]
  不給資料夾時，讀這台電腦的「學習紀錄」。可以一次給多個（例如「學習紀錄」和「收到的學習紀錄」）。

讀「學習紀錄/字幕/*.json」，每支影片有三份稿：
  辨識原稿（raw）：AI 聽出來、還沒套錯字規則
  AI 稿（auto）：套完自動改規則、人工改之前
  定稿：人工校對後存檔的字幕（同名 .srt）
算法：每份稿把字幕串成一段，去掉空白和標點，跟定稿逐字比對，
  更正次數 = 換字＋補字＋刪字；每 100 字更正量 = 更正次數 ÷ 定稿字數 × 100。
  整批用「總更正次數 ÷ 總字數」，長片、短片照字數加權。
另外列出 confirm 規則的接受率（接受 ÷（接受＋略過））。
"""
import json
import re
import sys
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

PUNCT = re.compile(r"[\s，。、！？；：「」『』（）()《》〈〉…—\-,.!?;:\"'~～]+")


def norm(lines):
    return PUNCT.sub("", "".join(lines or []))


def edits(a, b):
    """a 改成 b 要幾次（換字、補字、刪字各算一字）。"""
    n = 0
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "equal":
            n += max(i2 - i1, j2 - j1)
    return n


def srt_text(p):
    return [l.strip() for l in p.read_text(encoding="utf-8-sig").splitlines()
            if l.strip() and not l.strip().isdigit() and "-->" not in l]


def main(folders):
    rows, events = [], []
    for f in folders:
        for meta in sorted((f / "字幕").glob("*.json")):
            srt = meta.with_suffix(".srt")
            if not srt.exists():
                continue
            m = json.loads(meta.read_text(encoding="utf-8"))
            if m.get("src") != "ai" or not m.get("auto"):
                continue                                  # 載入現成字幕的不算（不是 AI 產生的）
            final = norm(srt_text(srt))
            if not final:
                continue
            rows.append({"name": meta.stem, "show": m.get("show") or "未分類", "n": len(final),
                         "auto": edits(norm(m["auto"]), final),
                         "raw": edits(norm(m["raw"]), final) if m.get("raw") else None})
        for ev in f.glob("檢查紀錄_*.jsonl"):
            events += [json.loads(l) for l in ev.read_text(encoding="utf-8").splitlines() if l.strip()]

    print(f"# 字幕準確度量測（{len(rows)} 支 AI 產生、已存檔的影片）\n")
    if not rows:
        print("還沒有資料：要有人用新版工作室「AI 產生字幕 → 校對 → 存檔」過，才量得到。")
    else:
        print("| 影片 | 節目 | 定稿字數 | 辨識原稿→定稿（每 100 字） | AI 稿→定稿（每 100 字） |")
        print("| --- | --- | --- | --- | --- |")
        per = lambda e, n: f"{e} 處（{e / n * 100:.1f}）" if e is not None else "—（舊版沒存原稿）"
        for r in rows:
            print(f"| {r['name']} | {r['show']} | {r['n']} | {per(r['raw'], r['n'])} | {per(r['auto'], r['n'])} |")
        print("\n## 整批（照字數加權）")
        groups = defaultdict(list)
        for r in rows:
            groups[r["show"]].append(r)
        for name, rs in [("全部", rows)] + sorted(groups.items()):
            n = sum(r["n"] for r in rs)
            a = sum(r["auto"] for r in rs)
            both = [r for r in rs if r["raw"] is not None]
            line = f"- {name}（{len(rs)} 支、{n} 字）：AI 稿每 100 字要人工改 {a / n * 100:.1f} 字"
            if both:
                nb = sum(r["n"] for r in both)
                raw = sum(r["raw"] for r in both) / nb * 100
                auto = sum(r["auto"] for r in both) / nb * 100
                line += f"；有原稿的 {len(both)} 支：原稿 {raw:.1f} → 套規則後 {auto:.1f}（自動改規則每 100 字省 {raw - auto:.1f} 字）"
            print(line)
        print("\n註：這是「人工校對改了多少」，不完全等於辨識錯誤率（刪贅詞、改說法也算在內）。")

    print("\n## confirm 規則接受率（只看已經按過接受或略過的）")
    cnt = defaultdict(lambda: {"accept": 0, "skip": 0, "vids": set()})
    for e in events:
        if e.get("kind") in ("accept", "skip") and e.get("rule"):
            c = cnt[e["rule"]]
            c[e["kind"]] += 1
            c["vids"].add(e.get("video"))
    if not cnt:
        print("還沒有紀錄。")
    for rule, c in sorted(cnt.items(), key=lambda x: -(x[1]["accept"] + x[1]["skip"])):
        tot = c["accept"] + c["skip"]
        print(f"- {rule}｜接受 {c['accept']}／{tot}（{c['accept'] / tot * 100:.0f}%）｜{len(c['vids'])} 支影片")
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1:
        dirs = [Path(a) for a in sys.argv[1:]]
    else:
        import paths
        dirs = [paths.LEARN]
    sys.exit(main(dirs))
