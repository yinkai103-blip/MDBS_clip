#!/usr/bin/env python3
"""字幕工作室（本機版）：上傳 MP4 → 自動產生字幕 → 邊看邊修 → 輸出 SRT 與燒好字幕的 MP4。

一般人請用根目錄的「字幕工作室_Windows.bat」或「字幕工作室_Mac.command」啟動。
進階：python3 tools/studio.py [--port 8765] [--no-browser]
所有檔案都留在這台電腦：影片暫存在 work/，輸出放在 輸出/。
"""
import argparse, csv, json, math, mimetypes, os, re, shutil, subprocess, sys, threading, time, traceback
import urllib.error, urllib.parse, urllib.request, uuid, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import paths  # noqa: E402

for _s in (sys.stdout, sys.stderr):              # Windows 主控台或管線的編碼不一定能印中文，印不出來的字換成 ?，不要當掉
    try:
        _s.reconfigure(errors="replace") if _s.isatty() else _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if sys.stdout is None or sys.stderr is None:     # Mac 的 .app 沒有終端機視窗：訊息寫進記錄檔
    paths.CACHE.mkdir(parents=True, exist_ok=True)
    sys.stdout = sys.stderr = open(paths.CACHE / "studio.log", "a", encoding="utf-8", buffering=1)

ROOT = paths.APP
for _ext, _type in ((".m4a", "audio/mp4"), (".mp4", "video/mp4"), (".srt", "text/plain")):
    mimetypes.add_type(_type, _ext)          # Windows 登錄檔的對應不一定對，固定下來
WORK, OUT, FONTS, DATA = paths.WORK, paths.OUT, paths.FONTS, paths.DATA
FONT_FILE = FONTS / "NotoSansTC.ttf"
FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/notosanstc/NotoSansTC%5Bwght%5D.ttf"
MODELS = {"準確（較慢）": "large-v3-turbo", "快速（較不準）": "small"}
SIZES = {"小": 16, "中": 20, "大": 24}

import auto_subtitle as A  # noqa: E402
import dbsync
import numfmt  # noqa: E402
import learn  # noqa: E402

try:
    VERSION = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))["version"]
except Exception:
    VERSION = ""
UPDATE = {}            # 安裝版：GitHub 上有新版時，{"version", "url"}
SYNC = {}              # 詞庫同步結果
last_ping = [time.time()]


def ssl_contexts():
    """先用系統的憑證；Mac 上打包的版本可能沒有，再用 certifi 附的。"""
    import ssl
    yield ssl.create_default_context()
    try:
        import certifi
        yield ssl.create_default_context(cafile=certifi.where())
    except Exception:
        pass


def sync_data():
    """從 GitHub 把最新詞庫合併進本機（只加新詞、不蓋掉使用者改過的）。開發用的 git 資料夾不同步。"""
    global SYNC
    if (ROOT / ".git").exists() and not os.environ.get("SUBTITLE_DATA_URL"):
        return
    try:
        cfg = json.loads((ROOT / "tools" / "update_config.json").read_text(encoding="utf-8"))
        err = ""
        for ctx in ssl_contexts():
            try:
                if os.environ.get("SUBTITLE_DATA_URL"):          # 測試用：指定詞庫來源
                    base = os.environ["SUBTITLE_DATA_URL"].rstrip("/") + "/"
                    def fetch(name, ctx=ctx):
                        try:
                            with urllib.request.urlopen(base + urllib.parse.quote(name), timeout=8, context=ctx) as r:
                                return r.read().decode("utf-8-sig")
                        except urllib.error.HTTPError as e:
                            if e.code == 404:
                                return None
                            raise
                else:
                    fetch = dbsync.github_fetcher(cfg.get("repo") or "", cfg.get("branch") or "main", ssl_ctx=ctx)
                fetch("programs.csv")
                break
            except Exception as e:
                err = str(e)
                if "CERTIFICATE" not in err.upper():
                    raise
        report = dbsync.sync_dir(DATA, fetch)
        SYNC = dbsync.save_status(DATA, report)
        n = sum(v["added"] + v["updated"] for v in report.values())
        print(f"詞庫已同步：新增或更新 {n} 列" if n else "詞庫已是最新")
    except Exception as e:
        old = {}
        try:
            old = json.loads((DATA / ".同步狀態.json").read_text(encoding="utf-8"))
        except Exception:
            pass
        SYNC = {"when": old.get("when", ""), "report": {}, "error": f"{type(e).__name__}: {e}"[:200]}
        print(f"（詞庫沒辦法同步，先用本機的：{type(e).__name__}）")


def check_update():
    """安裝版不能自己換檔案，只檢查 GitHub 有沒有新版，有的話在畫面上提示下載。"""
    try:
        cfg = json.loads((ROOT / "tools" / "update_config.json").read_text(encoding="utf-8"))
        repo = cfg.get("repo") or ""
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
            return
        req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/latest",
                                     headers={"User-Agent": "subtitle-studio", "Accept": "application/vnd.github+json"})
        rel = None
        for ctx in ssl_contexts():
            try:
                with urllib.request.urlopen(req, timeout=10, context=ctx) as r:
                    rel = json.load(r)
                break
            except urllib.error.URLError as e:
                if "CERTIFICATE" not in str(e):
                    raise
        if rel is None:
            return
        latest = rel.get("tag_name", "").lstrip("v")
        num = lambda v: tuple(int(x) for x in re.findall(r"\d+", v))
        if latest and num(latest) > num(VERSION):
            UPDATE.update(version=latest, url=rel.get("html_url") or f"https://github.com/{repo}/releases/latest")
    except Exception as e:
        print(f"（檢查新版失敗：{type(e).__name__}）")

jobs, jobs_lock = {}, threading.Lock()


def ffmpeg():
    """優先用隨附的 ffmpeg（一定有 libass 能燒字幕），沒有才用系統裝的。"""
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        exe = shutil.which("ffmpeg")
        if exe:
            return exe
        raise RuntimeError("找不到 ffmpeg，沒辦法處理影片")


def safe_name(name):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name).strip(" .") or "video.mp4"
    return name[-120:]


def video_of(vid):
    d = WORK / re.sub(r"[^a-f0-9]", "", vid)
    meta = d / "meta.json"
    if not meta.exists():
        raise FileNotFoundError("找不到這支影片，請重新選擇影片")
    m = json.loads(meta.read_text(encoding="utf-8"))
    return d, d / m["file"], m["name"]


def new_job(kind, fn):
    jid = uuid.uuid4().hex[:12]
    job = {"id": jid, "kind": kind, "state": "running", "pct": 0, "msg": "準備中…", "result": None}
    with jobs_lock:
        jobs[jid] = job

    def run():
        try:
            job["result"] = fn(lambda pct, msg: job.update(pct=round(pct, 1), msg=msg))
            job.update(state="done", pct=100)
        except Exception as e:  # 把錯誤用白話回給畫面
            traceback.print_exc()
            job.update(state="error", msg=f"失敗：{e}")
    threading.Thread(target=run, daemon=True).start()
    return job


def do_transcribe(vid, show, model, lang, teachers=()):
    d, video, _ = video_of(vid)

    def fn(report):
        words, raw = [], []
        subs = A.transcribe(video, show or None, model, lang, lambda stage, pct, msg: report(pct, msg), words, teachers, raw)
        A.write_srt(subs, d / "auto.srt")
        (d / "raw.json").write_text(json.dumps({"model": model, "show": show, "teachers": list(teachers), "lines": raw,
                                                "at": time.strftime("%Y-%m-%dT%H:%M")}, ensure_ascii=False), encoding="utf-8")
        (d / "words.json").write_text(json.dumps({"model": model, "words": words}, ensure_ascii=False), encoding="utf-8")
        return {"subs": [{"s": s, "e": e, "t": t} for s, e, t in subs]}
    return fn


def pcm(path, rate=4000, secs=600):
    """把影片前 secs 秒的聲音轉成單聲道數列（給雙機對齊用）。"""
    import numpy as np
    r = subprocess.run([ffmpeg(), "-hide_banner", "-v", "error", "-i", str(path), "-t", str(secs), "-vn",
                        "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"], capture_output=True)
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError("讀不到影片的聲音，這支影片可能沒有聲音軌")
    return np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32)


def find_offset(a_path, b_path, rate=4000):
    """回傳 (off, 信心)：A 機時間 = B 機時間 + off。用 GCC-PHAT 互相關找兩支聲音的時間差。"""
    import numpy as np
    a, b = pcm(a_path, rate), pcm(b_path, rate)
    n = 1 << int(np.ceil(np.log2(len(a) + len(b))))
    X = np.fft.rfft(a - a.mean(), n) * np.conj(np.fft.rfft(b - b.mean(), n))
    cc = np.fft.irfft(X / (np.abs(X) + 1e-9), n)
    cc = np.concatenate((cc[-(len(b) - 1):], cc[:len(a)]))       # lag 從 -(len(b)-1) 到 len(a)-1
    k = int(np.argmax(cc))
    lag = k - (len(b) - 1)
    peak = cc[k]
    conf = float(peak / (np.std(cc) + 1e-9))
    return lag / rate, conf


def audio_quality(x):
    """整支聲音的乾淨程度：人聲比背景大多少 dB（越大越乾淨）。回傳 (分數, dB, 幾乎沒聲音, 破音)。"""
    import numpy as np
    db, band = frame_feats(x)
    if len(db) == 0:
        return -99.0, 0.0, True, False
    loud = float(np.percentile(db, 90))
    snr = loud - max(float(np.percentile(db, 10)), -70.0)       # 數位全靜音不讓分數虛高
    voice = float(np.mean(band[db >= loud - 6]))                # 大聲的地方是不是人聲（不是風聲、轟轟聲）
    clip = bool(np.mean(np.abs(x.astype(np.int32)) >= 32700) > 0.001)
    dead = loud < -50
    return snr + 6 * voice - (6 if clip else 0) - (60 if dead else 0), round(snr), dead, clip


def pick_audio(va, vb, off, aligned):
    """挑整支當主要聲音的那一台。對齊有把握時只比兩台都有錄到的那一段。"""
    xa, xb = pcm_full(va), pcm_full(vb)
    if aligned:
        lag = int(round(off * SR_ANA))                          # A 時間 = B 時間 + off
        ya, yb = xa[max(lag, 0):], xb[max(-lag, 0):]
        m = min(len(ya), len(yb))
        if m >= SR_ANA * 10:
            xa, xb = ya[:m], yb[:m]
    qa, qb = audio_quality(xa), audio_quality(xb)
    close = abs(qa[0] - qb[0]) < 3
    cam = "A" if close or qa[0] >= qb[0] else "B"
    return {"cam": cam, "close": close, "A": {"snr": qa[1], "dead": qa[2], "clip": qa[3]},
            "B": {"snr": qb[1], "dead": qb[2], "clip": qb[3]}}


def do_sync(a, b):
    _, va, _ = video_of(a)
    _, vb, _ = video_of(b)

    def fn(report):
        report(10, "比對兩台的聲音，找出時間差…")
        off, conf = find_offset(va, vb)
        report(60, "比較哪一台的聲音比較乾淨…")
        try:
            pick = pick_audio(va, vb, off, conf >= 8)
        except RuntimeError:                                    # 某一台沒有聲音軌
            pick = None
        return {"off": round(off, 3), "conf": round(conf, 1), "ok": conf >= 8, "pick": pick}
    return fn


# ---------- 錯字檢查 ----------
def check_subs(subs, show, teachers=()):
    """逐條比對錯字表（每次重讀，使用者改了專有名詞馬上生效），回傳修改建議。"""
    rules = []
    for r in csv.DictReader(open(DATA / "asr_fixes.csv", encoding="utf-8-sig")):
        if dbsync.applies(r.get("節目"), show, teachers):
            try:
                re.sub(r["尋找（Regex）"], r["取代為"], "")     # 「取代為」寫錯的規則跳過
                rules.append((re.compile(r["尋找（Regex）"]), r["取代為"], r.get("處理方式") or "confirm", r.get("說明") or "",
                              f"{(r.get('節目') or '').strip()}｜{(r.get('尋找（Regex）') or '').strip()}｜{(r.get('取代為') or '').strip()}"))
            except (re.error, IndexError):
                continue
    out = []
    for i, u in enumerate(subs):
        t = u.get("t") or ""
        for rx, rep, how, note, rid in rules:
            for m in rx.finditer(t):
                fix = m.expand(rep)
                if fix == m.group(0):
                    continue
                out.append({"i": i, "a": m.start(), "b": m.end(), "found": m.group(0), "fix": fix,
                            "kind": "錯字" if how == "auto" else "待確認", "note": note, "rule": rid})
        for a, z, found, fix in numfmt.suggest(t):
            out.append({"i": i, "a": a, "b": z, "found": found, "fix": fix, "kind": "待確認",
                        "note": "數字寫法統一成阿拉伯數字，數值不改", "rule": "共通｜數字寫法｜阿拉伯數字"})
        m = re.search(r"[，。、；]+$", t)
        if m:
            out.append({"i": i, "a": m.start(), "b": m.end(), "found": m.group(0), "fix": "", "kind": "標點", "note": "字幕句尾不加標點"})
    out.sort(key=lambda x: (x["i"], x["a"]))
    return out


# ---------- 雙機智能聲音 ----------
SR_ANA = 8000          # 分析用取樣率
FRAME = 0.05           # 每格 50 毫秒


def pcm_full(path, rate=SR_ANA, start=0.0):
    """整支影片的聲音（單聲道 int16）。start>0 從該秒開始；start<0 前面補靜音。"""
    import numpy as np
    cmd = [ffmpeg(), "-hide_banner", "-v", "error"] + (["-ss", f"{start:.3f}"] if start > 0 else []) + [
        "-i", str(path), "-vn", "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError("讀不到影片的聲音，這支影片可能沒有聲音軌")
    x = np.frombuffer(r.stdout, dtype=np.int16)
    if start < 0:
        x = np.concatenate([np.zeros(int(round(-start * rate)), np.int16), x])
    return x


def voice_mask(db, band):
    """每格有沒有人聲：高出當下背景 10 dB、人聲頻段為主、音量有起伏。"""
    import numpy as np
    snr = db - local_floor(db)
    k6 = int(0.6 / FRAME)
    mod = np.sqrt(np.maximum(smooth(db ** 2, k6) - smooth(db, k6) ** 2, 0))
    return (smooth(snr, 3) >= 10) & (band >= 0.4) & (mod >= 3)


def frame_feats(x, rate=SR_ANA):
    """每 50 毫秒一格：整體音量(dB)、人聲頻段(300–3400 Hz)占比。"""
    import numpy as np
    n = int(rate * FRAME)
    m = len(x) // n
    if m == 0:
        return np.zeros(0), np.zeros(0)
    f = x[: m * n].astype(np.float32).reshape(m, n) / 32768
    db = 10 * np.log10((f ** 2).mean(1) + 1e-10)
    spec = np.abs(np.fft.rfft(f * np.hanning(n), axis=1)) ** 2
    fr = np.fft.rfftfreq(n, 1 / rate)
    band = spec[:, (fr >= 300) & (fr <= 3400)].sum(1) / (spec.sum(1) + 1e-12)
    return db, band


def smooth(v, k):
    import numpy as np
    if k <= 1 or len(v) == 0:
        return v
    return np.convolve(v, np.ones(k) / k, mode="same")


def local_floor(db, win=4.0, q=10):
    """每一格附近（前後 win 秒）的背景音量：取那段時間裡最安靜的 q% 。"""
    import numpy as np
    m, step = len(db), int(1 / FRAME)
    half = int(win / FRAME)
    cs = np.arange(0, m, step)
    fl = [np.percentile(db[max(0, c - half): c + half + 1], q) for c in cs]
    return np.interp(np.arange(m), cs, fl) if len(cs) > 1 else np.full(m, fl[0] if fl else 0.0)


def plan_smart(dbA, bandA, dbB, bandB):
    """回傳片段 [(開始秒, 結束秒, 'A'|'B'|'mute')] 與每台的背景音量。

    人聲比背景大得多、人聲頻段占比高的那一台＝收音比較乾淨（像指向性麥克風）。
    兩台都只有背景聲的地方靜音。"""
    import numpy as np
    m = min(len(dbA), len(dbB))
    dbA, bandA, dbB, bandB = dbA[:m], bandA[:m], dbB[:m], bandB[:m]
    lfA, lfB = local_floor(dbA), local_floor(dbB)
    floorA, floorB = np.median(lfA), np.median(lfB)
    snrA, snrB = dbA - lfA, dbB - lfB                   # 比當下的背景大多少
    k = int(0.5 / FRAME)
    sA = smooth(snrA, k) + 6 * smooth(bandA, k)       # 分數：高出背景幾 dB，再加人聲頻段的加分
    sB = smooth(snrB, k) + 6 * smooth(bandB, k)
    # 有人在說話：明顯高出當下的背景（12 dB）、人聲頻段為主，而且音量一字一字起伏（雜音很平穩）
    k6 = int(0.6 / FRAME)
    modA = np.sqrt(np.maximum(smooth(dbA ** 2, k6) - smooth(dbA, k6) ** 2, 0))
    modB = np.sqrt(np.maximum(smooth(dbB ** 2, k6) - smooth(dbB, k6) ** 2, 0))
    talkA = (smooth(snrA, 4) >= 12) & (bandA >= 0.45) & (modA >= 4)
    talkB = (smooth(snrB, 4) >= 12) & (bandB >= 0.45) & (modB >= 4)
    talk = fill_short(talkA | talkB, int(0.3 / FRAME), True)   # 不到 0.3 秒的「人聲」多半是雜音
    pad = int(0.3 / FRAME)                              # 人聲前後各留 0.3 秒，不切到字頭字尾
    talk = np.convolve(talk.astype(float), np.ones(2 * pad + 1), mode="same") > 0
    gap = int(1.0 / FRAME)                              # 不到 1 秒的停頓不靜音
    talk = fill_short(talk, gap, False)
    big = int(2.0 / FRAME)                              # 至少 2 秒才換台
    pick = smooth((sB - sA).astype(float), big) > 0
    lab = np.where(talk, np.where(pick, 2, 1), 0)
    for v in (1, 2):                                    # 太短的 A/B 片段併到旁邊
        lab = merge_short(lab, v, big)
    segs, i = [], 0
    names = {0: "mute", 1: "A", 2: "B"}
    while i < m:
        j = i
        while j < m and lab[j] == lab[i]:
            j += 1
        segs.append((round(i * FRAME, 2), round(j * FRAME, 2), names[int(lab[i])]))
        i = j
    return segs, float(floorA), float(floorB)


def fill_short(mask, n, val):
    """把長度小於 n、值為 val 的連續段翻成另一個值。"""
    out = mask.copy()
    i, m = 0, len(mask)
    while i < m:
        j = i
        while j < m and mask[j] == mask[i]:
            j += 1
        if mask[i] == val and j - i < n and i > 0 and j < m:
            out[i:j] = not val
        i = j
    return out


def merge_short(lab, v, n):
    out = lab.copy()
    i, m = 0, len(lab)
    while i < m:
        j = i
        while j < m and out[j] == out[i]:
            j += 1
        if out[i] == v and j - i < n:
            left = out[i - 1] if i > 0 else 0
            right = out[j] if j < m else 0
            other = left if left not in (0, v) else right if right not in (0, v) else None
            if other is not None:
                out[i:j] = other
        i = j
    return out


def render_smart(va, vb, off, segs, out, report, rate=48000):
    """依片段把兩台的聲音接成一條（A 機時間），換台和靜音處 30 毫秒淡入淡出。"""
    import numpy as np
    total = duration_of(va) or (segs[-1][1] if segs else 0)
    ctl = 1000                                          # 每毫秒一個音量控制點
    nC = int(total * ctl) + 2
    gA, gB = np.zeros(nC, np.float32), np.zeros(nC, np.float32)
    for s0, s1, src in segs:
        a, b = int(s0 * ctl), min(nC, int(s1 * ctl))
        if src == "A":
            gA[a:b] = 1
        elif src == "B":
            gB[a:b] = 1
    ramp = np.ones(30, np.float32) / 30                 # 30 毫秒
    gA, gB = np.convolve(gA, ramp, "same"), np.convolve(gB, ramp, "same")

    def dec(path, start):
        cmd = [ffmpeg(), "-hide_banner", "-v", "error"] + (["-ss", f"{start:.3f}"] if start > 0 else []) + [
            "-i", str(path), "-vn", "-ac", "2", "-ar", str(rate)]
        if start < 0:
            cmd += ["-af", f"adelay={round(-start * 1000)}:all=1"]
        return subprocess.Popen(cmd + ["-f", "s16le", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    pa, pb = dec(va, 0), dec(vb, -off)                  # B 機：A 時間 t = B 時間 + off
    enc = subprocess.Popen([ffmpeg(), "-hide_banner", "-v", "error", "-y", "-f", "s16le", "-ac", "2", "-ar", str(rate),
                            "-i", "-", "-t", f"{total:.3f}", "-c:a", "aac", "-b:a", "192k", str(out)],
                           stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    chunk, pos = rate, 0                                # 一次一秒
    while True:
        ra = pa.stdout.read(chunk * 4)
        if not ra:
            break
        rb = pb.stdout.read(len(ra))
        xa = np.frombuffer(ra[: len(ra) // 4 * 4], np.int16).reshape(-1, 2).astype(np.float32)
        xb = np.frombuffer(rb[: len(rb) // 4 * 4], np.int16).reshape(-1, 2).astype(np.float32)
        if len(xb) < len(xa):
            xb = np.vstack([xb, np.zeros((len(xa) - len(xb), 2), np.float32)])
        t = (pos + np.arange(len(xa))) / rate * ctl
        ia = np.interp(t, np.arange(nC), gA)[:, None]
        ib = np.interp(t, np.arange(nC), gB)[:, None]
        y = np.clip(xa * ia + xb * ib, -32768, 32767).astype(np.int16)
        enc.stdin.write(y.tobytes())
        pos += len(xa)
        report(55 + min(44, pos / rate / max(total, 1) * 44), f"做出智能聲音… {min(100, pos / rate / max(total, 1) * 100):.0f}%")
    for p in (pa, pb):
        p.stdout.close(); p.wait()
    enc.stdin.close()
    if enc.wait() != 0:
        raise RuntimeError("做智能聲音失敗：" + enc.stderr.read().decode("utf-8", "replace")[-300:])


def do_roughcut(vid, show, model, lang, teachers=()):
    """AI 智能順剪：用逐字時間找口頭禪、NG 重講、沒辨識到的聲音（只回傳建議）。"""
    import roughcut
    d, video, _ = video_of(vid)

    def fn(report):
        cache = d / "words.json"
        words = None
        if cache.exists():
            j = json.loads(cache.read_text(encoding="utf-8"))
            words = [tuple(w) for w in j.get("words") or []] or None
        if words is None:
            words = []
            A.transcribe(video, show or None, model, lang, lambda stage, pct, msg: report(pct * 0.85, msg), words, teachers)
            cache.write_text(json.dumps({"model": model, "words": words}, ensure_ascii=False), encoding="utf-8")
        report(88, "找出口頭禪和 NG 重講…")
        db, band = frame_feats(pcm_full(video))
        voiced = voice_mask(db, band).tolist() if len(db) else None
        cuts = roughcut.analyze(words, voiced, FRAME)
        return {"cuts": cuts, "words": len(words)}
    return fn


def video_info(path):
    """(寬, 高, 每秒格數 Fraction)"""
    from fractions import Fraction
    r = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5}).*?([\d.]+) fps", r.stderr)
    if not m:
        raise RuntimeError("讀不到影片的畫面資訊")
    f = float(m[3])
    ntsc = {23.98: Fraction(24000, 1001), 29.97: Fraction(30000, 1001), 59.94: Fraction(60000, 1001)}
    fps = next((v for k, v in ntsc.items() if abs(f - k) < 0.01), Fraction(round(f * 1000), 1000).limit_denominator(1001))
    return int(m[1]), int(m[2]), fps


def do_cut_export(project, shots, a, b, off_b, audio, srt, want, size, margin, tag="順剪"):
    """順剪版輸出。shots：[{s, e, cam}]（A 機時間），audio：{id, off}（聲音檔時間 = A 時間 − off）。"""
    import numpy as np
    da, va, name = video_of(a)
    vb = video_of(b)[1] if b else None
    _, apath, _ = video_of(audio["id"]) if audio and audio.get("id") else (None, va, None)
    a_off = float((audio or {}).get("off") or 0)
    off_b = float(off_b or 0)
    folder = project_dir(video_of(project or a)[2])
    stem = safe_name(Path(name).stem) + "_" + ("雙機" if tag == "雙機" else "順剪")

    def fn(report):
        w, h, fps = video_info(va)
        dur_b = duration_of(vb) if vb else 0
        # 對齊到影格、B 機沒拍到的地方改用 A 機、相鄰同一台合併
        plan = []
        for sh in shots:
            f0, f1 = round(sh["s"] * fps), round(sh["e"] * fps)
            if f1 <= f0:
                continue
            cam = sh.get("cam") or "A"
            pieces = [(f0, f1, "A")]
            if cam == "B" and vb:                     # B 機只拍到 [off_b, off_b + 長度]，沒拍到的部分用 A 機
                b0 = max(f0, math.ceil((off_b + 0.001) * fps))
                b1 = min(f1, math.floor((off_b + dur_b - 0.05) * fps))
                if b1 > b0:
                    pieces = [p for p in ((f0, b0, "A"), (b0, b1, "B"), (b1, f1, "A")) if p[1] > p[0]]
            for p0, p1, c in pieces:
                if plan and plan[-1][2] == c and plan[-1][1] == p0:
                    plan[-1][1] = p1
                else:
                    plan.append([p0, p1, c])
        if not plan:
            raise RuntimeError("剪完沒有東西了，請檢查順剪清單")
        work = WORK / uuid.uuid4().hex[:16]
        work.mkdir(parents=True)
        vf = f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps}"
        lst = []
        for k, (f0, f1, cam) in enumerate(plan):
            src, ss = (vb, f0 / fps - off_b) if cam == "B" else (va, f0 / fps)
            seg = work / f"seg{k:05}.mp4"
            r = subprocess.run([ffmpeg(), "-hide_banner", "-v", "error", "-y", "-ss", f"{float(ss):.4f}", "-i", str(src),
                                "-frames:v", str(f1 - f0), "-an", "-vf", vf, "-c:v", "libx264", "-preset", "veryfast",
                                "-crf", "18", "-pix_fmt", "yuv420p", "-video_track_timescale", "90000", str(seg)],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            if r.returncode != 0:
                raise RuntimeError("剪片失敗：" + r.stderr[-300:])
            lst.append(f"file '{seg.name}'")
            report(2 + (k + 1) / len(plan) * 63, f"剪片中 {k + 1}/{len(plan)} 段")
        (work / "list.txt").write_text("\n".join(lst), encoding="utf-8")
        # 聲音：逐段取出、補齊到剛好的長度，接成一條
        report(66, "接聲音…")
        rate = 48000
        enc = subprocess.Popen([ffmpeg(), "-hide_banner", "-v", "error", "-y", "-f", "s16le", "-ac", "2", "-ar", str(rate),
                                "-i", "-", "-c:a", "aac", "-b:a", "192k", str(work / "audio.m4a")], stdin=subprocess.PIPE)
        done_frames, done_samples = 0, 0
        for f0, f1, cam in plan:
            done_frames += f1 - f0
            need = round(done_frames / fps * rate) - done_samples
            start = float(f0 / fps) - a_off
            pre = 0
            if start < 0:
                pre, start = min(need, round(-start * rate)), 0.0
            r = subprocess.run([ffmpeg(), "-hide_banner", "-v", "error", "-ss", f"{start:.4f}", "-i", str(apath), "-vn",
                                "-t", f"{(need - pre) / rate + 0.05:.4f}", "-ac", "2", "-ar", str(rate), "-f", "s16le", "-"],
                               capture_output=True)
            x = np.frombuffer(r.stdout, np.int16).reshape(-1, 2)[: need - pre]
            x = np.vstack([np.zeros((pre, 2), np.int16), x, np.zeros((need - pre - len(x), 2), np.int16)])
            enc.stdin.write(x.tobytes())
            done_samples += need
        enc.stdin.close()
        if enc.wait() != 0:
            raise RuntimeError("接聲音失敗")
        report(70, "合成影片…")
        clean = work / "video.mp4"
        r = subprocess.run([ffmpeg(), "-hide_banner", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", "list.txt",
                            "-i", "audio.m4a", "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-movflags", "+faststart", clean.name],
                           cwd=work, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            raise RuntimeError("合成失敗：" + r.stderr[-300:])
        for f in work.glob("seg*.mp4"):
            f.unlink()
        (work / "meta.json").write_text(json.dumps({"name": stem + ".mp4", "file": "video.mp4"}, ensure_ascii=False), encoding="utf-8")
        (work / "subs.srt").write_text(srt, encoding="utf-8")
        result = {"files": [], "folder": str(folder), "shots": len(plan),
                  "length": round(float(done_frames / fps), 2)}
        if want.get("srt"):
            out = folder / f"{stem}_字幕.srt"
            out.write_text(srt, encoding="utf-8-sig")
            result["files"].append({"label": "順剪", "kind": "srt", "url": dl_url(out)})
        if want.get("clean"):
            out = folder / f"{stem}_無字幕.mp4"
            shutil.copy(clean, out)
            result["files"].append({"label": "順剪", "kind": "clean", "url": dl_url(out)})
        if want.get("video"):
            ensure_font(report)
            out = burn(work, clean, folder / f"{stem}_含字幕.mp4", None, size, margin,
                       lambda pct, msg: report(72 + pct * 0.28, "燒字幕：" + msg), True)
            result["files"].append({"label": "順剪", "kind": "video", "url": dl_url(out)})
        return result
    return fn


def do_smart(a, b, off):
    da, va, na = video_of(a)
    _, vb, _ = video_of(b)
    off = float(off)

    def fn(report):
        report(5, "讀 A 機的聲音…")
        xa = pcm_full(va)
        report(20, "讀 B 機的聲音…")
        xb = pcm_full(vb, start=-off)                   # 對齊到 A 機時間
        report(35, "比較兩台的收音品質…")
        segs, fa, fb = plan_smart(*frame_feats(xa), *frame_feats(xb))
        tot = sum(e - s for s, e, _ in segs) or 1
        share = {k: round(sum(e - s for s, e, v in segs if v == k) / tot * 100) for k in ("A", "B", "mute")}
        mid = uuid.uuid4().hex[:16]
        d = WORK / mid
        d.mkdir(parents=True)
        report(55, "做出智能聲音…")
        render_smart(va, vb, off, segs, d / "smart.m4a", report)
        (d / "meta.json").write_text(json.dumps({"name": Path(na).stem + "_智能聲音.m4a", "file": "smart.m4a"},
                                                ensure_ascii=False), encoding="utf-8")
        return {"id": mid, "off": off, "share": share, "segs": [{"s": s, "e": e, "src": v} for s, e, v in segs],
                "floor": {"A": round(fa, 1), "B": round(fb, 1)}}
    return fn


def duration_of(path):
    r = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(path)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0


def ensure_font(report):
    if FONT_FILE.exists():
        return
    FONTS.mkdir(exist_ok=True)
    report(1, "第一次輸出影片，下載字幕字型（約 12 MB）…")
    tmp = FONT_FILE.with_suffix(".part")
    with urllib.request.urlopen(FONT_URL, timeout=60) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    tmp.replace(FONT_FILE)


def project_dir(name):
    """每支影片一個資料夾：輸出／影片名稱／"""
    d = OUT / safe_name(Path(name).stem)
    d.mkdir(parents=True, exist_ok=True)
    return d


def do_save_srt(vid, srt, label="", project=None):
    d, _, name = video_of(vid)
    stem = Path(name).stem + (f"_{label}" if label else "")
    out = project_dir(video_of(project)[2] if project else name) / f"{safe_name(stem)}_字幕.srt"
    out.write_text(srt, encoding="utf-8-sig")
    (d / "subs.srt").write_text(srt, encoding="utf-8")
    return out


def do_export(targets, size, margin, project=None):
    """targets: [{id, srt, video(含字幕), clean(無字幕), label, audio: {id, delta} 或 None}]，每台各輸出一份。
    檔案放在 輸出／A 機影片名稱／ 裡。"""
    OUT.mkdir(parents=True, exist_ok=True)
    folder = project_dir(video_of(project or targets[0]["id"])[2])
    plan, used = [], set()
    for t in targets:
        d, video, name = video_of(t["id"])
        stem = safe_name(Path(name).stem)
        if stem in used:
            stem += "_" + (t.get("label") or "2")
        used.add(stem)
        srt_out = folder / f"{stem}_字幕.srt"
        srt_out.write_text(t["srt"], encoding="utf-8-sig")
        (d / "subs.srt").write_text(t["srt"], encoding="utf-8")
        plan.append((t, d, video, stem, srt_out))

    def fn(report):
        result = {"files": [], "folder": str(folder)}
        jobs_ = [(x, True) for x in plan if x[0].get("video")] + [(x, False) for x in plan if x[0].get("clean")]
        for t, d, video, stem, srt_out in plan:
            result["files"].append({"label": t.get("label") or "", "kind": "srt", "url": dl_url(srt_out)})
        if any(w for _, w in jobs_):
            ensure_font(report)
        for i, ((t, d, video, stem, srt_out), with_subs) in enumerate(jobs_):
            tag = (f"{t['label']}" if t.get("label") else "") + ("含字幕" if with_subs else "無字幕")
            part = lambda pct, msg, i=i, tag=tag: report((i * 100 + pct) / len(jobs_), f"{tag}：{msg}")
            out = burn(d, video, folder / f"{stem}_{'含字幕' if with_subs else '無字幕'}.mp4", t.get("audio"),
                       size, margin, part, with_subs)
            result["files"].append({"label": t.get("label") or "", "kind": "video" if with_subs else "clean", "url": dl_url(out)})
        return result
    return fn


def dl_url(path):
    return "/download/" + urllib.parse.quote(Path(path).relative_to(OUT).as_posix())


def burn(d, video, mp4_out, audio, size, margin, report, with_subs=True):
        total = duration_of(video) or 1
        fonts_rel = os.path.relpath(FONTS, d).replace("\\", "/")
        style = (f"FontName=Noto Sans TC,FontSize={SIZES.get(size, 20)},Bold=1,PrimaryColour=&H00FFFFFF,"
                 f"OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=1,MarginV={int(margin)}")
        tmp = d / "burn.mp4"
        cmd = [ffmpeg(), "-hide_banner", "-y", "-i", video.name]
        amap = ["-map", "0:v:0", "-map", "0:a:0?"]
        if audio and audio.get("id"):                    # 換成主要聲音（依兩台的時間差對齊）
            _, apath, _ = video_of(audio["id"])
            delta = float(audio.get("delta") or 0)
            cmd += (["-ss", f"{delta:.3f}"] if delta > 0 else []) + ["-i", str(apath)]
            af = (f"adelay={round(-delta * 1000)}:all=1," if delta < 0 else "") + "apad"   # 主要聲音較晚開始：前面補靜音
            amap = ["-map", "0:v:0", "-map", "1:a:0", "-af", af, "-shortest"]
        if with_subs:
            vcodec = ["-vf", f"subtitles=subs.srt:charenc=UTF-8:fontsdir={fonts_rel}:force_style='{style}'",
                      "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
        else:
            vcodec = ["-c:v", "copy"]                     # 沒字幕：畫面直接複製，不重新壓縮，很快
        cmd += [*amap, *vcodec, "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                "-progress", "pipe:1", "-nostats", tmp.name]
        report(2, "開始把字幕燒進影片…" if with_subs else "開始輸出沒字幕的影片…")
        p = subprocess.Popen(cmd, cwd=d, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             encoding="utf-8", errors="replace")
        err = []
        threading.Thread(target=lambda: err.extend(p.stderr), daemon=True).start()
        t0 = time.time()
        for line in p.stdout:
            if line.startswith("out_time_us=") and line.strip()[12:].isdigit():
                done = int(line.strip()[12:]) / 1e6
                pct = min(99, done / total * 100)
                used = time.time() - t0
                left = int(used / pct * (100 - pct)) if pct > 1 else 0
                report(pct, f"輸出影片 {pct:.0f}%" + (f"，約剩 {left // 60} 分 {left % 60} 秒" if left else ""))
        if p.wait() != 0:
            raise RuntimeError("ffmpeg 輸出失敗：" + "".join(err[-5:]).strip()[-300:])
        shutil.move(str(tmp), mp4_out)
        return mp4_out


def open_folder(path):
    path.mkdir(exist_ok=True)
    if sys.platform.startswith("win"):
        os.startfile(path)  # noqa
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def body_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def send_file(self, path, download_name=None):
        size = path.stat().st_size
        start, end = 0, size - 1
        rng = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if rng and (rng[1] or rng[2]):
            if rng[1]:
                start = int(rng[1]); end = int(rng[2]) if rng[2] else end
            else:
                start = size - int(rng[2])
            end = min(end, size - 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if download_name:
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(download_name))
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(path, "rb") as f:
            f.seek(start)
            left = end - start + 1
            try:
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        p = urllib.parse.unquote(u.path)
        q = urllib.parse.parse_qs(u.query)
        try:
            if p in ("/", "/index.html"):
                return self.send_file(ROOT / "tools" / "subtitle_editor.html")
            if p == "/api/info":
                shows = [r["節目"] for r in A.read_csv("programs.csv")]
                teachers = [{"name": r.get("老師", ""), "alias": r.get("別名", ""), "shows": r.get("常上節目", "")}
                            for r in A.read_csv("teachers.csv") if r.get("老師")]
                return self.send_json({"mode": "studio", "version": VERSION, "installed": paths.FROZEN,
                                       "dataDir": str(DATA), "outDir": str(OUT), "update": UPDATE or None,
                                       "shows": shows, "teachers": teachers, "sync": SYNC or None,
                                       "models": list(MODELS), "sizes": list(SIZES)})
            if p == "/api/ping":
                last_ping[0] = time.time()
                return self.send_json({"ok": True})
            if p == "/api/job":
                job = jobs.get(q.get("id", [""])[0])
                return self.send_json(job or {"state": "error", "msg": "找不到工作"})
            if p.startswith("/media/"):
                _, video, _ = video_of(p.split("/")[2])
                return self.send_file(video)
            if p.startswith("/download/"):
                rel = p[len("/download/"):]                      # p 已經解碼過
                f = (OUT / rel).resolve()
                if f.is_file() and OUT.resolve() in f.parents:      # 只給輸出資料夾裡面的檔案
                    return self.send_file(f, f.name)
            self.send_error(404)
        except FileNotFoundError as e:
            self.send_json({"error": str(e)}, 404)

    def do_POST(self):
        p = urllib.parse.urlparse(self.path).path
        try:
            if p == "/api/upload":
                name = safe_name(urllib.parse.unquote(self.headers.get("X-Filename", "video.mp4")))
                vid = uuid.uuid4().hex[:16]
                d = WORK / vid
                d.mkdir(parents=True)
                ext = Path(name).suffix.lower() or ".mp4"
                left = int(self.headers.get("Content-Length") or 0)
                with open(d / f"video{ext}", "wb") as f:
                    while left > 0:
                        chunk = self.rfile.read(min(1 << 20, left))
                        if not chunk:
                            break
                        f.write(chunk)
                        left -= len(chunk)
                (d / "meta.json").write_text(json.dumps({"name": name, "file": f"video{ext}"}, ensure_ascii=False),
                                             encoding="utf-8")
                return self.send_json({"id": vid, "name": name, "url": f"/media/{vid}"})
            b = self.body_json()
            if p == "/api/transcribe":
                model = MODELS.get(b.get("model"), "large-v3-turbo")
                job = new_job("transcribe", do_transcribe(b["id"], b.get("show"), model, b.get("lang") or "zh", tuple(b.get("teachers") or ())))
                return self.send_json(job)
            if p == "/api/export":
                targets = b.get("targets") or [{"id": b["id"], "srt": b["srt"], "video": bool(b.get("video"))}]
                job = new_job("export", do_export(targets, b.get("size", "中"), b.get("margin", 24), b.get("project")))
                return self.send_json(job)
            if p == "/api/check":
                return self.send_json({"items": check_subs(b.get("subs") or [], b.get("show") or "", tuple(b.get("teachers") or ()))})
            if p == "/api/learn":
                raw = None
                if b.get("src") == "ai":                 # 這支是 AI 產生的：附上套規則前的辨識原稿
                    try:
                        rp = video_of(b.get("id") or "")[0] / "raw.json"
                        raw = json.loads(rp.read_text(encoding="utf-8")).get("lines") if rp.exists() else None
                    except Exception:
                        raw = None
                n = learn.save_video(paths.LEARN, b.get("id") or "", b.get("name") or "", b.get("show") or "",
                                     b.get("teachers") or [], b.get("src") or "", b.get("orig") or [], b.get("final") or [],
                                     srt=b.get("srt") or "", raw=raw)
                return self.send_json({"n": n})
            if p == "/api/learn-event":
                learn.add_event(paths.LEARN, {k: b.get(k) for k in ("kind", "found", "fix", "rule", "type", "show", "teachers", "video", "name", "near")})
                return self.send_json({"ok": True})
            if p == "/api/save-srt":
                out = do_save_srt(b["id"], b["srt"], b.get("label") or "", b.get("project"))
                return self.send_json({"ok": True, "path": str(out), "folder": str(out.parent)})
            if p == "/api/cut-export":
                return self.send_json(new_job("cut", do_cut_export(b.get("project"), b["shots"], b["a"], b.get("b"), b.get("offB"),
                                                                b.get("audio"), b.get("srt") or "", b.get("want") or {},
                                                                b.get("size", "中"), b.get("margin", 24), b.get("tag") or "順剪")))
            if p == "/api/adrisk":
                import roughcut
                return self.send_json({"cuts": roughcut.ad_risk(b.get("subs") or [])})
            if p == "/api/roughcut":
                model = MODELS.get(b.get("model"), "large-v3-turbo")
                return self.send_json(new_job("roughcut", do_roughcut(b["id"], b.get("show"), model, b.get("lang") or "zh", tuple(b.get("teachers") or ()))))
            if p == "/api/smart":
                return self.send_json(new_job("smart", do_smart(b["a"], b["b"], b.get("off", 0))))
            if p == "/api/sync":
                return self.send_json(new_job("sync", do_sync(b["a"], b["b"])))
            if p == "/api/open-folder":
                which = b.get("which")
                target = DATA if which == "data" else OUT
                if which == "project" and b.get("id"):
                    target = project_dir(video_of(b["id"])[2])
                open_folder(target)
                return self.send_json({"ok": True})
            self.send_error(404)
        except FileNotFoundError as e:
            self.send_json({"error": str(e)}, 404)
        except Exception as e:
            traceback.print_exc()
            self.send_json({"error": str(e)}, 500)


def selftest():
    """打包後的自我檢查（GitHub 打包時會跑）：套件、ffmpeg、繁體轉換、VAD 模型都在。"""
    import faster_whisper, opencc, roughcut, learn, dbsync  # noqa: F401
    exe = ffmpeg()
    r = subprocess.run([exe, "-hide_banner", "-version"], capture_output=True, text=True)
    assert r.returncode == 0, "ffmpeg 不能執行"
    assert "libass" in r.stdout, "ffmpeg 沒有 libass，不能燒字幕"
    assert opencc.OpenCC("s2twp").convert("软件") == "軟體", "繁體轉換不正常"
    vad = list(Path(faster_whisper.__file__).parent.glob("assets/*.onnx"))
    assert vad, "缺少 VAD 模型檔"
    import numpy  # noqa: F401
    assert (ROOT / "tools" / "subtitle_editor.html").exists() and (ROOT / "data" / "programs.csv").exists()
    paths.prepare()
    assert (DATA / "glossary.csv").exists()
    print(f"selftest ok：{VERSION}，ffmpeg={exe}，資料夾={paths.HOME}")


def running(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/info", timeout=1.5) as r:
            return json.load(r).get("mode") == "studio"
    except Exception:
        return False


def idle_watch(srv, minutes):
    """畫面關掉一段時間（而且沒有工作在跑）就自動結束，安裝版不會一直佔著電腦。"""
    while True:
        time.sleep(30)
        busy = any(j["state"] == "running" for j in list(jobs.values()))
        if not busy and time.time() - last_ping[0] > minutes * 60:
            print("畫面已經關掉一段時間，字幕工作室自動結束。")
            srv.shutdown()
            return


def main():
    ap = argparse.ArgumentParser(description="字幕工作室（本機版）")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    paths.prepare()
    if running(a.port):                       # 已經開著：直接打開畫面就好
        print("字幕工作室已經在執行，直接打開畫面。")
        if not a.no_browser:
            webbrowser.open(f"http://127.0.0.1:{a.port}/")
        return
    for port in range(a.port, a.port + 20):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), H)
            break
        except OSError:
            continue
    else:
        sys.exit("找不到可用的連接埠")
    url = f"http://127.0.0.1:{port}/"
    print(f"字幕工作室已啟動：{url}\n使用期間請不要關閉這個視窗。要結束時直接關掉視窗即可。")
    threading.Thread(target=sync_data, daemon=True).start()
    if paths.FROZEN:
        print(f"專有名詞：{DATA}\n輸出：{OUT}")
        threading.Thread(target=check_update, daemon=True).start()
        threading.Thread(target=idle_watch, args=(srv, 20), daemon=True).start()
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
