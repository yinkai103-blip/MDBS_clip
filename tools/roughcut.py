"""AI 智能順剪：從逐字時間找出口頭禪、NG 重講、沒辨識到的聲音，列成「建議剪掉的片段」。

全部只是建議，畫面上會列出來讓使用者勾選確認，不會自動套用。
時間都以傳進來的那支聲音為準（秒）。
"""
import re
from difflib import SequenceMatcher

# 單獨出現幾乎一定是口頭禪：預設勾選
FILLER_STRONG = {"嗯", "呃", "額", "啊", "欸", "誒", "ㄜ", "蛤", "唔", "噢", "嗯嗯", "呃呃", "啊啊", "um", "uh", "erm", "hmm"}
# 常是口頭禪，但也常是正常用詞：列出來，預設不勾
FILLER_WEAK = {"那個", "就是", "就是說", "然後", "對", "對對", "對對對", "所以說", "這個", "like", "so"}

PUNCT = re.compile(r"[\s，。、！？；：,.!?;:…「」『』（）()\"'～~-]+")


def norm(t):
    return PUNCT.sub("", t or "").lower()


def phrases(words, gap=0.45):
    """依停頓把字串成一句一句：[(開始, 結束, 文字, [字的索引])]"""
    out, cur = [], []
    for i, (s, e, t) in enumerate(words):
        if cur and (s - words[cur[-1]][1] >= gap or re.search(r"[。！？!?]$", words[cur[-1]][2].strip())):
            out.append(cur)
            cur = []
        cur.append(i)
    if cur:
        out.append(cur)
    return [(words[c[0]][0], words[c[-1]][1], "".join(words[i][2] for i in c), c) for c in out]


def find_fillers(words, ph):
    cuts = []
    for s, e, text, idx in ph:
        whole = norm(text)
        if len(idx) <= 2 and whole in FILLER_WEAK:                 # 整句只有「那個」「就是」
            cuts.append({"s": s, "e": e, "why": "口頭禪", "text": text.strip(), "on": False, "sure": "可能"})
            continue
        for k, i in enumerate(idx):
            w = norm(words[i][2])
            if w in FILLER_STRONG:
                cuts.append({"s": words[i][0], "e": words[i][1], "why": "口頭禪", "text": words[i][2].strip(), "on": True, "sure": "很可能"})
    return cuts


def find_ng(ph, window=12.0, min_len=4, ratio=0.8):
    """前一句講到一半，下一句（或下下句）又從頭講一次：剪掉前面那次。"""
    cuts = []
    for i in range(len(ph)):
        s, e, text, _ = ph[i]
        a = norm(text)
        if len(a) < min_len:
            continue
        for j in (i + 1, i + 2):
            if j >= len(ph) or ph[j][0] - e > window:
                break
            b = norm(ph[j][2])
            if len(b) < len(a):                     # 後面那次比較短，不像重講
                continue
            r = SequenceMatcher(None, a, b[: len(a)]).ratio()
            if r >= ratio or b.startswith(a[: max(min_len, int(len(a) * .85))]):
                cuts.append({"s": s, "e": ph[j][0], "why": "NG 重講", "text": text.strip(), "on": True,
                             "sure": "很可能" if r >= 0.9 else "可能", "keep": ph[j][2].strip()[:30]})
                break
    return cuts


def find_voiced_gaps(words, voiced, frame, min_run=0.25, short=1.2):
    """字和字之間有聲音卻沒有字（辨識常把「嗯…」或重講略過）。
    voiced：每格（frame 秒）是否有人聲的布林陣列。在每個空檔裡找連續有聲音的片段。"""
    cuts = []
    bounds = [(0.0, words[0][0])] if words else []
    bounds += [(words[k - 1][1], words[k][0]) for k in range(1, len(words))]
    for g0, g1 in bounds:
        if g1 - g0 < min_run:
            continue
        a, b = int(g0 / frame) + 1, min(len(voiced), int(g1 / frame))   # 空檔頭尾各讓一格，避免算到旁邊的字
        i = a
        while i < b:
            if not voiced[i]:
                i += 1
                continue
            j = i
            while j < b and voiced[j]:
                j += 1
            if (j - i) * frame >= min_run:
                s0, s1 = i * frame, j * frame
                long_ = s1 - s0 > short
                cuts.append({"s": s0, "e": s1, "why": "沒辨識到的聲音", "on": not long_, "sure": "可能" if long_ else "很可能",
                             "text": "（比較長，可能是正話沒辨識到，請聽聽看）" if long_ else "（可能是嗯、啊或重講，聽聽看）"})
            i = j
    return cuts


def merge(cuts, pad=0.04):
    """排序、去掉重疊；邊界各內縮一點，避免切到旁邊的字。"""
    cuts = sorted(cuts, key=lambda c: (c["s"], -c["e"]))
    out = []
    for c in cuts:
        c = dict(c, s=round(c["s"] + pad, 3), e=round(c["e"] - pad, 3))
        if c["e"] - c["s"] < 0.08:
            continue
        if out and c["s"] < out[-1]["e"]:
            p = out[-1]
            if c["e"] > p["e"]:                       # 部分重疊：較長的優先，另一段接在後面
                if c["e"] - c["s"] > p["e"] - p["s"]:
                    out[-1] = c
                else:
                    c = dict(c, s=p["e"])
                    if c["e"] - c["s"] >= 0.08:
                        out.append(c)
            continue
        out.append(c)
    return out


def analyze(words, voiced=None, frame=0.05):
    ph = phrases(words)
    cuts = find_fillers(words, ph) + find_ng(ph)
    if voiced is not None:
        cuts += find_voiced_gaps(words, voiced, frame)
    return merge(cuts)


# ---------- 投廣風險 ----------
# 要投放廣告的版本才用。只是編輯審核的提示，不是法律認定；類型對照 docs/SOP_校對規則.md。
# (類型, 風險, 比對式)。「高」預設勾選要剪，「中」只列出不勾。
AD_RULES = [
    ("療效承諾", "高", r"治癒|根治|非常有效|積極治療"),
    ("優勢宣稱", "高", r"起效快|快速起效|很快就?起效|時效長|長效|安全性(也|比較|也比較)?高"),
    ("消費情境推銷", "高", r"用我們的產品|參加婚禮"),
    ("療效暗示", "中", r"恢復正常|回到正常|化毒為藥|安全(又|且|而且)?(更)?有效|治療(的)?(效果|機會)"),
    ("數據外推或省錢承諾", "中", r"維持了?(一|1)年|省(了|下)?很多(的)?(時間和)?費用|節省.{0,4}費用"),
    ("與競品比較", "中", r"抗藥性|一般的產品|其他的?產品"),
    ("最高級或絕對化", "中", r"(全世界|全球)首創|全球前[0-9一二三四五六七八九十兩]+|完全沒有|保證"),
    ("驚悚字眼", "中", r"死亡|喪生|死了"),
]


def ad_risk(subs, gap=1.5):
    """subs：[{s,e,t}]。回傳建議剪掉的片段；相鄰的風險字幕併成一段。"""
    hit = {}                                                  # 字幕索引 -> {(類型, 風險)}
    texts = [re.sub(r"\s+", "", u.get("t") or "") for u in subs]
    for kind, level, pat in AD_RULES:
        for i, t in enumerate(texts):
            for m in re.finditer(pat, t):
                hit.setdefault(i, set()).add((kind, level))
            if i + 1 < len(texts) and subs[i + 1]["s"] - subs[i]["e"] < gap:   # 字眼被切成兩條
                if any(m.start() < len(t) < m.end() for m in re.finditer(pat, t + texts[i + 1])):
                    for k in (i, i + 1):
                        hit.setdefault(k, set()).add((kind, level))
    out = []
    for i in sorted(hit):
        u, high = subs[i], any(lv == "高" for _, lv in hit[i])
        p = out[-1] if out else None
        if p and u["s"] - p["e"] < gap and p["on"] == high:
            p["e"] = max(p["e"], u["e"])
            p["text"] += " " + (u.get("t") or "")
            p["kinds"] |= {k for k, _ in hit[i]}
        else:
            out.append({"s": u["s"], "e": u["e"], "why": "投廣風險", "on": high, "sure": "高" if high else "中",
                        "text": u.get("t") or "", "kinds": {k for k, _ in hit[i]}})
    for c in out:
        c["note"] = "、".join(sorted(c.pop("kinds")))
    return out
