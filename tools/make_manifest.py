#!/usr/bin/env python3
"""發新版用：重算 manifest.json（版本號＋每個檔案的 SHA-256）。

    python3 tools/make_manifest.py "這次改了什麼" ["第二點"...]

版本號自動用今天日期，同一天第二次發就是 .2、.3…
啟動檔（.bat / .command）不在自動更新範圍：執行中的 .bat 被替換會出錯。
"""
import hashlib, json, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIREMENTS = ["faster-whisper", "opencc-python-reimplemented", "av<16", "imageio-ffmpeg"]
SKIP = {"tools/update_config.json"}


def files():
    out = [ROOT / "先看我.txt"]
    for d, pats in (("tools", ("*.py", "*.html")), ("data", ("*.csv",)), ("docs", ("*.md", "img/*.jpg"))):
        for pat in pats:
            out += sorted((ROOT / d).glob(pat))
    return [p for p in out if p.is_file() and p.relative_to(ROOT).as_posix() not in SKIP]


def main():
    old = {}
    try:
        old = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    except Exception:
        pass
    today = time.strftime("%Y.%m.%d")
    prev = str(old.get("version", ""))
    n = int(prev.rsplit(".", 1)[1]) + 1 if prev.startswith(today + ".") else 1
    m = {
        "version": f"{today}.{n}",
        "notes": sys.argv[1:],
        "requirements": REQUIREMENTS,
        "files": {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files()},
    }
    (ROOT / "manifest.json").write_text(json.dumps(m, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"manifest.json → {m['version']}，{len(m['files'])} 個檔案")


if __name__ == "__main__":
    main()
