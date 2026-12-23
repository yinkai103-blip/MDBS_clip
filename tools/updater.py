#!/usr/bin/env python3
"""字幕工作室：啟動前自動更新。

1. 到 GitHub 讀最新的 manifest.json，有新版就下載有變的檔案（逐一核對 SHA-256），
   全部下載成功才一次換上；使用者自己改過的檔案會先備份到「備份」資料夾。
2. 依 manifest.json 的 requirements 安裝或更新 Python 套件。
沒有網路、還沒設定 GitHub 位置、或任何一步出錯時，都直接用現有版本，不會擋住啟動。
只用 Python 標準函式庫，所以在套件裝好之前也能執行。
"""
import hashlib, json, os, re, ssl, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "manifest.json"
CONFIG = ROOT / "tools" / "update_config.json"
ALLOWED = ("tools/", "data/", "docs/", "先看我.txt", "manifest.json")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def merge_csv(local_path, remote_path):
    """詞庫合併：只加新詞、不蓋掉使用者改過的。失敗就回傳 False（改用整檔替換＋備份）。"""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import dbsync
        name = local_path.name
        base_p = local_path.parent / ".上次同步" / name
        remote = remote_path.read_text(encoding="utf-8-sig")
        fields, rows, _ = dbsync.merge(name, local_path.read_text(encoding="utf-8-sig"), remote,
                                       base_p.read_text(encoding="utf-8-sig") if base_p.exists() else None)
        dbsync.write_rows(local_path, fields, rows)
        base_p.parent.mkdir(parents=True, exist_ok=True)
        base_p.write_text(remote, encoding="utf-8")
        return True
    except Exception as e:
        print(f"（詞庫合併失敗，改用新版並備份你的：{e}）")
        return False


def vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v)))


def load(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def ctx():
    try:
        import certifi  # 套件裝好後才有；Mac 的 python.org 版沒有內建憑證
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def get(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "subtitle-studio-updater", "Cache-Control": "no-cache"})
    for c in (ssl.create_default_context(), ctx()):     # 先用系統憑證，不行再用 certifi
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=c) as r:
                return r.read()
        except urllib.error.URLError as e:
            if "CERTIFICATE" not in str(e):
                raise
            err = e
    raise err


def base_url():
    if os.environ.get("SUBTITLE_UPDATE_BASE"):           # 測試用
        return os.environ["SUBTITLE_UPDATE_BASE"].rstrip("/") + "/"
    cfg = load(CONFIG, {})
    repo = (cfg.get("repo") or "").strip()
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        return None
    return f"https://raw.githubusercontent.com/{repo}/{cfg.get('branch') or 'main'}/"


def safe(rel):
    return (not rel.startswith(("/", "\\")) and ".." not in Path(rel).parts and ":" not in rel
            and any(rel == a or rel.startswith(a) for a in ALLOWED))


def update():
    base = base_url()
    if not base:
        return
    local = load(MANIFEST, {"version": "0", "files": {}})
    try:
        remote = json.loads(get(base + "manifest.json", timeout=8))
    except Exception as e:
        print(f"（沒辦法檢查更新，先用現有版本：{type(e).__name__}）")
        return
    if vtuple(remote.get("version")) <= vtuple(local.get("version")):
        print(f"已是最新版 {local.get('version')}")
        return
    print(f"發現新版 {remote['version']}（目前 {local.get('version')}），下載中…")
    todo = []
    for rel, h in remote.get("files", {}).items():
        if not safe(rel):
            continue
        p = ROOT / rel
        if p.exists() and sha(p) == h:
            continue
        todo.append((rel, h))
    stage = Path(tempfile.mkdtemp(prefix="update_", dir=ROOT))
    try:
        for rel, h in todo:                                   # 先全部下載、核對
            data = get(base + urllib.parse.quote(rel))
            if hashlib.sha256(data).hexdigest() != h:
                raise ValueError(f"{rel} 檔案核對不符")
            (stage / rel).parent.mkdir(parents=True, exist_ok=True)
            (stage / rel).write_bytes(data)
        backup = ROOT / "備份" / time.strftime("%Y%m%d_%H%M%S")
        kept, merged = [], []
        for rel, h in todo:                                   # 再一次換上
            p = ROOT / rel
            if p.exists() and sha(p) != local.get("files", {}).get(rel):
                (backup / rel).parent.mkdir(parents=True, exist_ok=True)
                (backup / rel).write_bytes(p.read_bytes())
                if rel.startswith("data/") and rel.endswith(".csv") and merge_csv(p, stage / rel):
                    merged.append(rel)                         # 詞庫：合併，不蓋掉你改過的
                    continue
                kept.append(rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            os.replace(stage / rel, p)
        MANIFEST.write_text(json.dumps(remote, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"已更新到 {remote['version']}，換了 {len(todo)} 個檔案。")
        for n in remote.get("notes", [])[:8]:
            print("  ・" + n)
        if merged:
            print(f"詞庫有你自己改過的地方，已把新詞合併進去（{len(merged)} 個檔案），原本的備份在：{backup}")
        if kept:
            print(f"你自己改過的 {len(kept)} 個檔案已備份到：{backup}")
    except Exception as e:
        print(f"（更新沒有完成，先用現有版本：{e}）")
    finally:
        for f in sorted(stage.rglob("*"), reverse=True):
            f.unlink() if f.is_file() else f.rmdir()
        stage.rmdir()


def deps():
    if sys.prefix == sys.base_prefix:                        # 只裝進 .venv，不動系統的 Python
        return True
    need = load(MANIFEST, {}).get("requirements") or []
    mark = Path(sys.prefix) / "deps.json"
    if not need or load(mark, None) == need:
        return True
    print("安裝需要的套件，第一次約需幾分鐘…")
    r = subprocess.call([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", *need])
    if r == 0:
        mark.write_text(json.dumps(need), encoding="utf-8")
        return True
    print("套件安裝失敗，請確認網路連線後再試一次。")
    return False


if __name__ == "__main__":
    try:
        update()
    except Exception as e:
        print(f"（更新檢查出錯，先用現有版本：{e}）")
    sys.exit(0 if deps() else 1)
