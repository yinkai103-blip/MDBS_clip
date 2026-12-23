#!/usr/bin/env python3
"""自動上字幕：從影片產生帶時間軸的繁體中文 SRT。

用法:
  python3 tools/auto_subtitle.py 影片.mp4 --show 明燈奇案
  python3 tools/auto_subtitle.py 影片.mp4 --show 教主有約 --model small   # 比較快、比較不準

做的事：
1. 用 Whisper（faster-whisper）辨識語音，先把該節目的專有名詞和老師名字當提示餵給模型。
2. 轉成台灣繁體（OpenCC s2twp）。
3. 依字數（每行最多 15 字）和停頓切成字幕，去掉句尾標點，每條至少 0.8 秒。
4. 套用 data/asr_fixes.csv 裡標為 auto 的錯字規則。
5. 存成「影片名_自動字幕.srt」，再列出需要人工確認的地方。
之後用 tools/subtitle_editor.html 微調時間。
"""
import argparse, csv, pathlib, re, subprocess, sys, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import paths  # noqa: E402
from dbsync import applies  # noqa: E402
MAX_CHARS, MIN_SEC, GAP_SPLIT = 15, 0.8, 0.6
END_PUNCT = "。！？!?；;"
SOFT_PUNCT = "，,、：:"
ALL_PUNCT = END_PUNCT + SOFT_PUNCT + "…．.「」『』\"'"


def read_csv(name):
    p = paths.DATA / name
    return list(csv.DictReader(open(p, encoding="utf-8-sig"))) if p.exists() else []


def teacher_terms(teachers):
    """老師的名字、別名、專屬用語（給 Whisper 提示用）。"""
    out = []
    for r in read_csv("teachers.csv"):
        if r.get("老師") in teachers:
            for k in ("老師", "別名", "專屬用語"):
                out += re.split(r"[、，,／]", r.get(k) or "")
    return out


def build_prompt(show, teachers=()):
    """把專有名詞與老師名字做成 Whisper 的提示（繁體、有標點，模型會跟著用）。
    順序：這集的老師 → 老師專屬詞 → 節目詞 → 共通詞（越前面越重要，提示有長度上限）。"""
    teachers = tuple(t for t in (teachers or ()) if t)
    terms = teacher_terms(teachers)
    if not teachers:
        for r in read_csv("programs.csv"):
            if r["節目"] == show:
                terms += re.split(r"[、（）()]", r["代表老師／來賓"])
    rows = [r for r in read_csv("glossary.csv") if applies(r["適用節目"], show, teachers)]
    rows.sort(key=lambda r: 0 if "老師:" in r["適用節目"] else 1 if r["適用節目"] != "共通" else 2)
    for r in rows:
        terms += re.split(r"[／（）()：]", r["繁體中文慣用語"])
    seen, out = set(), []
    for t in (x.strip() for x in terms):
        if t and t not in seen and not t.startswith("簡稱") and not t.startswith("口語"):
            seen.add(t); out.append(t)
    head = f"歡迎收看財商名人堂《{show}》。" if show else "歡迎收看財商名人堂。"
    if teachers:
        head += "今天的老師是" + "、".join(teachers) + "。"
    return (head + "今天會談到：" + "、".join(out))[:400] + "。"


def load_rules(show, teachers=()):
    rules = []
    for r in read_csv("asr_fixes.csv"):
        if r["處理方式"] == "auto" and applies(r["節目"], show, teachers):
            try:
                rx = re.compile(r["尋找（Regex）"])
                rx.sub(r["取代為"], "")             # 「取代為」寫錯的規則跳過，不要讓整支影片失敗
            except (re.error, IndexError):
                continue
            rules.append((rx, r["取代為"]))
    return rules


def clean(text, rules, conv):
    text = conv(text)
    for pat, rep in rules:
        text = pat.sub(rep, text)
    text = re.sub(r"[，、：,:]", " ", text)          # 行內逗號改空格（台灣字幕慣例）
    text = re.sub(f"[{re.escape(ALL_PUNCT)}]+$", "", text.strip())
    text = re.sub(r"[。！？!?；;]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def visible_len(s):
    return len(re.sub(r"\s", "", s))


def to_lines(words):
    """words: [(start, end, text)] -> [(start, end, text)]，依字數、停頓、標點切行。"""
    lines, cur = [], []

    def flush():
        if cur:
            lines.append((cur[0][0], cur[-1][1], "".join(w[2] for w in cur)))
            cur.clear()

    for w in words:
        s, e, t = w
        if not t.strip():
            continue
        if cur:
            gap = s - cur[-1][1]
            n = visible_len("".join(x[2] for x in cur))
            prev = cur[-1][2].strip()[-1:]
            in_word = prev.isascii() and prev.isalnum() and t.strip()[:1].isascii() and t.strip()[:1].isalnum()
            if gap > GAP_SPLIT or (n + visible_len(t) > MAX_CHARS and not (in_word and n < MAX_CHARS + 4)):
                flush()
        cur.append(w)
        n = visible_len("".join(x[2] for x in cur))
        last = t.strip()[-1]
        if last in END_PUNCT or (last in SOFT_PUNCT and n >= 8):
            flush()
    flush()
    return merge_short(lines)


def merge_short(lines, short=3):
    """把只有一兩個字的零碎行併進前一行或後一行（不超過 MAX_CHARS + 3 字、間隔不到 0.5 秒）。"""
    out = []
    for i, (s, e, t) in enumerate(lines):
        if visible_len(t) < short:
            if out and s - out[-1][1] < 0.5 and visible_len(out[-1][2] + t) <= MAX_CHARS + 3:
                ps, pe, pt = out[-1]; out[-1] = (ps, e, pt + t); continue
            if i + 1 < len(lines) and lines[i + 1][0] - e < 0.5 and visible_len(t + lines[i + 1][2]) <= MAX_CHARS + 3:
                ns, ne, nt = lines[i + 1]; lines[i + 1] = (s, ne, t + nt); continue
        out.append((s, e, t))
    return out


def finish(lines, rules, conv):
    out = []
    for s, e, t in lines:
        t = clean(t, rules, conv)
        if t:
            out.append([s, e, t])
    for i, u in enumerate(out):                      # 每條至少 0.8 秒，但不蓋到下一條
        if u[1] - u[0] < MIN_SEC:
            limit = out[i + 1][0] if i + 1 < len(out) else u[0] + MIN_SEC
            u[1] = max(u[1], min(u[0] + MIN_SEC, limit))
    return out


def srt_time(t):
    ms = round(max(0, t) * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def write_srt(subs, path):
    with open(path, "w", encoding="utf-8") as f:
        for i, (s, e, t) in enumerate(subs, 1):
            f.write(f"{i}\n{srt_time(s)} --> {srt_time(e)}\n{t}\n\n")


_models = {}
_gpu_bad = False                                     # 顯示卡失敗過一次，就不再試


def transcribe(video, show=None, model_name="large-v3-turbo", lang="zh", progress=None, words_out=None, teachers=(), raw_out=None):
    """辨識影片，回傳 [[開始秒, 結束秒, 文字], ...]。progress(stage, pct, msg) 會被呼叫回報進度。"""
    progress = progress or (lambda *a: None)
    from faster_whisper import WhisperModel
    import opencc
    conv = opencc.OpenCC("s2twp").convert
    global _gpu_bad
    try:
        import ctranslate2
        device = "cuda" if not _gpu_bad and ctranslate2.get_cuda_device_count() > 0 else "cpu"
    except Exception:
        device = "cpu"

    def run(device):
        key = (model_name, device)
        if key not in _models:
            progress("model", 0, f"載入語音模型 {model_name}（{'顯示卡' if device == 'cuda' else 'CPU'}），第一次要先下載，請稍候…")
            _models[key] = WhisperModel(model_name, device=device,
                                        compute_type="float16" if device == "cuda" else "int8")
        segments, info = _models[key].transcribe(
            str(video), language=lang, initial_prompt=build_prompt(show, teachers),
            word_timestamps=True, vad_filter=True, condition_on_previous_text=False)
        total, t0, words = info.duration or 1, time.time(), []
        for seg in segments:
            words += [(w.start, w.end, w.word) for w in (seg.words or [])] or [(seg.start, seg.end, seg.text)]
            pct = min(100, seg.end / total * 100)
            used = int(time.time() - t0)
            left = int(used / pct * (100 - pct)) if pct > 1 else 0
            progress("transcribe", pct, f"辨識中 {pct:.0f}%　已用 {used // 60} 分 {used % 60} 秒" + (f"，約剩 {left // 60} 分" if left else ""))
        return words

    try:
        words = run(device)
    except Exception as e:
        # 有 NVIDIA 顯示卡、但缺顯示卡元件（cublas、cudnn 等 dll）時，改用 CPU 重做，之後這次開著都用 CPU
        if device != "cuda":
            raise
        print(f"顯示卡辨識失敗，改用 CPU：{e}", file=sys.stderr)
        _gpu_bad = True
        _models.pop((model_name, "cuda"), None)
        progress("model", 0, "顯示卡用不了（缺少顯示卡元件），改用 CPU 辨識，會慢一些…")
        words = run("cpu")
    progress("done", 100, "辨識完成")
    if words_out is not None:                        # 順剪要用的逐字時間（轉成繁體）
        words_out += [(round(s, 3), round(e, 3), conv(t)) for s, e, t in words]
    lines = to_lines(words)
    if raw_out is not None:                          # 辨識原稿：只轉繁體，不套錯字規則（量測規則省了多少工用）
        raw_out += [t for _, _, t in finish(lines, [], conv)]
    return finish(lines, load_rules(show, teachers), conv)


def main():
    shows = [r["節目"] for r in read_csv("programs.csv")]
    ap = argparse.ArgumentParser(description="從影片自動產生繁體中文 SRT")
    ap.add_argument("video")
    ap.add_argument("--show", choices=shows, help="節目名稱，用來載入專有名詞")
    ap.add_argument("--model", default="large-v3-turbo",
                    help="large-v3-turbo（預設，準）、medium、small（快）")
    ap.add_argument("--out", help="輸出 SRT 路徑")
    ap.add_argument("--lang", default="zh", help=argparse.SUPPRESS)
    a = ap.parse_args()

    video = pathlib.Path(a.video)
    if not video.exists():
        sys.exit(f"找不到影片：{video}")
    out = pathlib.Path(a.out) if a.out else video.with_name(video.stem + "_自動字幕.srt")

    def show_progress(stage, pct, msg):
        print(f"\r{msg}", end="" if stage == "transcribe" else "\n", flush=True)

    subs = transcribe(video, a.show, a.model, a.lang, show_progress)
    print()
    write_srt(subs, out)
    print(f"完成：{out}（{len(subs)} 條）\n")

    print("── 需要人工確認的地方 ──")
    cmd = [sys.executable, str(ROOT / "tools" / "check_subs.py"), str(out)]
    if a.show:
        cmd += ["--show", a.show]
    subprocess.run(cmd)
    print("\n下一步：用瀏覽器打開 tools/subtitle_editor.html，載入影片和這個 SRT 微調時間。")


if __name__ == "__main__":
    main()
