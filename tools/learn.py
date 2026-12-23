"""學習紀錄：比對「原稿」和「定稿」，只記下短的文字替換（例如「套力 → 套利」）。

不記：換行、時間、標點、整句刪除或改寫。同一支影片重複存檔只保留最後一次（一支影片只算一次）。
"""
import json
import re
import socket
import time
from difflib import SequenceMatcher

PUNCT = re.compile(r"[\s，。、！？；：,.!?;:…「」『』（）()\"'～~\-]")
MAX_LEN = 8          # 超過這個字數的替換視為改寫，不學
CTX = 10             # 前後各存幾個字


def visible(t):
    return PUNCT.sub("", t or "")


def _pairs(orig, final):
    """把原稿和定稿的字幕一條一條配對（切開、合併過的就整段配）。"""
    sm = SequenceMatcher(None, orig, final, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "replace":
            if i2 - i1 == j2 - j1:
                yield from zip(orig[i1:i2], final[j1:j2])
            else:
                yield "".join(orig[i1:i2]), "".join(final[j1:j2])


def _cjk(c):
    return bool(c) and not PUNCT.match(c)


def changes(orig, final):
    """orig、final：字幕文字的清單。回傳 [{from, to, context}]。"""
    out, seen = [], set()
    for a, b in _pairs(list(orig), list(final)):
        if SequenceMatcher(None, visible(a), visible(b), autojunk=False).ratio() < 0.6:
            continue                                    # 整句改寫，不學
        for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if op != "replace":
                continue
            while (len(visible(a[i1:i2])) < 2 or len(visible(b[j1:j2])) < 2) and i1 > 0 and j1 > 0 and _cjk(a[i1 - 1]) and a[i1 - 1] == b[j1 - 1]:
                i1, j1 = i1 - 1, j1 - 1                 # 往前擴成詞：「力→利」變「套力→套利」
            while (len(visible(a[i1:i2])) < 2 or len(visible(b[j1:j2])) < 2) and i2 < len(a) and j2 < len(b) and _cjk(a[i2]) and a[i2] == b[j2]:
                i2, j2 = i2 + 1, j2 + 1
            vx, vy = visible(a[i1:i2]), visible(b[j1:j2])
            if not vx or not vy or vx == vy or len(vx) > MAX_LEN or len(vy) > MAX_LEN:
                continue
            if (vx, vy) in seen:
                continue
            seen.add((vx, vy))
            out.append({"from": vx, "to": vy, "context": b[max(0, j1 - CTX):j2 + CTX]})
    return out


def safe(name):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", name or "影片")[:80]


def save_video(folder, video, name, show, teachers, src, orig, final, by=None, srt="", raw=None):
    """寫入（或覆蓋）這支影片的學習紀錄，回傳記到幾筆。定稿字幕另存一份到「字幕」資料夾（誤傷測試用）。"""
    if srt and final:
        d = folder / "字幕"
        d.mkdir(parents=True, exist_ok=True)
        tag = f"{show or '未分類'}_{safe(name)}_{(video or '')[:8]}"
        (d / f"{tag}.srt").write_text(srt, encoding="utf-8")
        meta = {"show": show, "teachers": list(teachers or []), "src": src, "video": video,
                "at": time.strftime("%Y-%m-%dT%H:%M"),
                "auto": list(orig or []),                # AI 稿（已套自動改規則、人工改之前）
                "raw": list(raw) if raw else None}       # 辨識原稿（套規則之前；只有 AI 產生的才有）
        (d / f"{tag}.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    ch = changes(orig, final)
    rec = {"video": video, "name": name, "show": show, "teachers": list(teachers or []), "src": src,
           "by": by or socket.gethostname(), "at": time.strftime("%Y-%m-%dT%H:%M"), "changes": ch}
    p = folder / f"影片_{safe(name)}_{(video or '')[:8]}.json"
    if ch:
        p.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    elif p.exists():
        p.unlink()
    return len(ch)


def add_event(folder, ev, by=None):
    """錯字檢查的「接受／略過」：一天一個檔，一行一筆。"""
    ev = dict(ev, by=by or socket.gethostname(), at=time.strftime("%Y-%m-%dT%H:%M:%S"))
    with open(folder / f"檢查紀錄_{time.strftime('%Y-%m-%d')}.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")
