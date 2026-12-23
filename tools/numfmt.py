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
SERIES = re.compile(f"{_PRE}((?:{_N}(?:到|至|或是|或者|或|、| )+)+){_N}(?=單位|倍|億)")
PHASE = [re.compile(r"([一二三四])(?=[abAB]?期臨床)"), re.compile(r"(?<=臨床第)([一二三四])(?=[abAB]?期)"),
         re.compile(r"(?<=第)([一二三])(?=[abAB]期)"), re.compile(r"(?<=臨床)([一二三])(?=[abAB]?期)")]
MONTH = re.compile(f"{_PRE}(十[一二])(?=月)")          # 一月～十月口語常指期間，只改十一、十二月
YEAR = re.compile("(?<![零〇一二三四五六七八九])二[零〇][零〇一二三四五六七八九]{2}(?=年)")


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
    # 連著講的：「四百 五百或是六百單位」→ 前面的也一起改
    for m in SERIES.finditer(text):
        for x in re.finditer(_N, m.group(1)):
            n = to_int(x.group(0))
            if n is not None and n >= 10:
                out.append((m.start(1) + x.start(), m.start(1) + x.end(), x.group(0), str(n)))
    for rx in PHASE:                                  # 二期臨床→2期臨床、第一b期→第1b期
        out += [(m.start(1), m.end(1), m.group(1), str(D[m.group(1)])) for m in rx.finditer(text)]
    for m in MONTH.finditer(text):
        out.append((m.start(1), m.end(1), m.group(1), str(to_int(m.group(1)))))
    for m in YEAR.finditer(text):                     # 二零二五年→2025年
        year = "".join(str(D.get(c, 0)) for c in m.group(0))
        out.append((m.start(), m.end(), m.group(0), year))
    return sorted(set(out))
