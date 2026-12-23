"""中文數字改阿拉伯數字（八成→8成、二十四小時→24小時、一百三十二億→132億）。
只改寫法、不改數值，一律「待確認」。拿不準的（二三十、十幾、一百二）不動。"""
import re

D = {"一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_d = "[一二兩三四五六七八九]"
_FORM = re.compile(f"(?:({_d})千)?(?:零?({_d})百)?(?:零?({_d})?(十)({_d})?|(零)?({_d}))?")
_N = "[零一二兩三四五六七八九十百千]+"


def to_int(s):
    """寫法完整的中文整數（1～9999）回傳數值，其他回傳 None。"""
    if s[:1] in ("百", "千", "零"):
        return None
    m = _FORM.fullmatch(s)
    if not m or not s:
        return None
    th, hu, tens, ten, one, zero, lone = m.groups()
    if (th or hu) and lone and not zero:          # 一百二＝120 的口語，不猜
        return None
    n = D.get(th, 0) * 1000 + D.get(hu, 0) * 100
    if ten:
        n += D.get(tens, 1) * 10 + D.get(one, 0)
    else:
        n += D.get(lone, 0)
    return n or None


# (比對式, 最小值)。前面是「數、幾、上、好、點、兆、萬、億」的不動：數十億、三點五億、一兆兩千億
_PRE = "(?<![數幾上好點兆萬億零一二兩三四五六七八九十百千半])"
RULES = [
    # 成：只認一到九；「八成是」「一成不變」「三成分」不是比例
    (re.compile(f"{_PRE}(?<!第)({_d})(?=成(?![為長功熟本績立果員分就交不是會都]))"), 1),
    (re.compile(f"{_PRE}(?<!第)({_N})(?=個?小時)"), 1),
    (re.compile(f"{_PRE}({_N})(?=億)"), 1),
    (re.compile(f"{_PRE}(?<!第)({_N})(?=個月)"), 2),
    (re.compile(f"(?<=第)({_N})(?=天)"), 1),
    (re.compile(f"{_PRE}({_N})(?=單位|倍)"), 10),
    # 年：「每一年」「第一年」「一年一度」「一年四季」「一年比一年」是慣用說法，不動
    (re.compile(f"{_PRE}(?<![第每這那某同頭隔比])({_N})(?=年(?![一四比又級]))"), 1),
]
# 百分之十→10%（百分之百、百分之零點五不動）
PERCENT = re.compile(f"百分之({_N})(?![點零一二兩三四五六七八九十百千])")


def suggest(text):
    """回傳 [(起, 迄, 原文, 改成)]，只框住數字那幾個字。"""
    out = []
    for rx, least in RULES:
        for m in rx.finditer(text):
            n = to_int(m.group(1))
            if n is not None and n >= least:
                out.append((m.start(1), m.end(1), m.group(1), str(n)))
    for m in PERCENT.finditer(text):
        n = to_int(m.group(1))
        if n is not None:
            out.append((m.start(), m.end(), m.group(0), f"{n}%"))
    return sorted(out)
