#!/usr/bin/env python3
"""打包分享版：dist/subtitle-studio.zip（最外層資料夾叫「字幕工作室」）。"""
import json, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
m = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
items = list(m["files"]) + ["manifest.json", "tools/update_config.json", "字幕工作室_Windows.bat", "字幕工作室_Mac.command"]
out = ROOT / "dist" / "subtitle-studio.zip"
out.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for rel in items:
        info = zipfile.ZipInfo.from_file(ROOT / rel, "字幕工作室/" + rel)
        if rel.endswith(".command"):
            info.external_attr = 0o100755 << 16           # Mac 解壓後可直接雙擊
        info.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(info, (ROOT / rel).read_bytes())
print(f"{out}（版本 {m['version']}，{len(items)} 個檔案）")
