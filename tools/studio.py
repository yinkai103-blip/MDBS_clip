#!/usr/bin/env python3
"""字幕工作室（本機版）：上傳 MP4 → 自動產生字幕 → 邊看邊修 → 輸出 SRT 與燒好字幕的 MP4。

一般人請用根目錄的「字幕工作室_Windows.bat」或「字幕工作室_Mac.command」啟動。
進階：python3 tools/studio.py [--port 8765] [--no-browser]
所有檔案都留在這台電腦：影片暫存在 work/，輸出放在 輸出/。
"""
import argparse, json, mimetypes, os, re, shutil, subprocess, sys, threading, time, traceback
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
WORK, OUT, FONTS, DATA = paths.WORK, paths.OUT, paths.FONTS, paths.DATA
FONT_FILE = FONTS / "NotoSansTC.ttf"
FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/notosanstc/NotoSansTC%5Bwght%5D.ttf"
MODELS = {"準確（較慢）": "large-v3-turbo", "快速（較不準）": "small"}
SIZES = {"小": 16, "中": 20, "大": 24}

import auto_subtitle as A  # noqa: E402

try:
    VERSION = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))["version"]
except Exception:
    VERSION = ""
UPDATE = {}            # 安裝版：GitHub 上有新版時，{"version", "url"}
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


def do_transcribe(vid, show, model, lang):
    d, video, _ = video_of(vid)

    def fn(report):
        subs = A.transcribe(video, show or None, model, lang, lambda stage, pct, msg: report(pct, msg))
        A.write_srt(subs, d / "auto.srt")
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


def do_sync(a, b):
    _, va, _ = video_of(a)
    _, vb, _ = video_of(b)

    def fn(report):
        report(10, "比對兩台的聲音，找出時間差…")
        off, conf = find_offset(va, vb)
        return {"off": round(off, 3), "conf": round(conf, 1), "ok": conf >= 8}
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


def do_export(targets, size, margin):
    """targets: [{id, srt, video(bool), label, audio: {id, delta} 或 None}]，每台各輸出一份。"""
    OUT.mkdir(exist_ok=True)
    plan, used = [], set()
    for t in targets:
        d, video, name = video_of(t["id"])
        stem = Path(name).stem
        if stem in used:
            stem += "_" + (t.get("label") or "2")
        used.add(stem)
        srt_out = OUT / f"{stem}_字幕.srt"
        srt_out.write_text(t["srt"], encoding="utf-8-sig")
        (d / "subs.srt").write_text(t["srt"], encoding="utf-8")
        plan.append((t, d, video, stem, srt_out))

    def fn(report):
        result = {"files": [], "folder": str(OUT)}
        vids = [x for x in plan if x[0].get("video")]
        for t, d, video, stem, srt_out in plan:
            result["files"].append({"label": t.get("label") or "", "kind": "srt", "url": f"/download/{srt_out.name}"})
        if vids:
            ensure_font(report)
        for i, (t, d, video, stem, srt_out) in enumerate(vids):
            part = lambda pct, msg, i=i: report((i * 100 + pct) / len(vids), (f"{t['label']}：" if t.get("label") else "") + msg)
            url = burn(d, video, stem, t.get("audio"), size, margin, part)
            result["files"].append({"label": t.get("label") or "", "kind": "video", "url": url})
        return result
    return fn


def burn(d, video, stem, audio, size, margin, report):
        mp4_out = OUT / f"{stem}_含字幕.mp4"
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
        cmd += ["-vf", f"subtitles=subs.srt:charenc=UTF-8:fontsdir={fonts_rel}:force_style='{style}'", *amap,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                "-progress", "pipe:1", "-nostats", tmp.name]
        report(2, "開始把字幕燒進影片…")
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
        return f"/download/{mp4_out.name}"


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
                return self.send_json({"mode": "studio", "version": VERSION, "installed": paths.FROZEN,
                                       "dataDir": str(DATA), "outDir": str(OUT), "update": UPDATE or None,
                                       "shows": shows, "models": list(MODELS), "sizes": list(SIZES)})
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
                f = OUT / Path(p[len("/download/"):]).name
                if f.exists():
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
                job = new_job("transcribe", do_transcribe(b["id"], b.get("show"), model, b.get("lang") or "zh"))
                return self.send_json(job)
            if p == "/api/export":
                targets = b.get("targets") or [{"id": b["id"], "srt": b["srt"], "video": bool(b.get("video"))}]
                job = new_job("export", do_export(targets, b.get("size", "中"), b.get("margin", 24)))
                return self.send_json(job)
            if p == "/api/sync":
                return self.send_json(new_job("sync", do_sync(b["a"], b["b"])))
            if p == "/api/open-folder":
                open_folder(DATA if b.get("which") == "data" else OUT)
                return self.send_json({"ok": True})
            self.send_error(404)
        except FileNotFoundError as e:
            self.send_json({"error": str(e)}, 404)
        except Exception as e:
            traceback.print_exc()
            self.send_json({"error": str(e)}, 500)


def selftest():
    """打包後的自我檢查（GitHub 打包時會跑）：套件、ffmpeg、繁體轉換、VAD 模型都在。"""
    import faster_whisper, opencc  # noqa: F401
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
