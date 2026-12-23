"""字幕工作室的資料夾位置。

- 原始碼版（解壓 zip、雙擊啟動檔）：一切都在程式資料夾裡（data/、輸出/、work/）。
- 安裝版（PyInstaller 打包）：程式檔唯讀；使用者自己的東西放在「文件/字幕工作室」：
    專有名詞/  節目、詞庫、錯字規則（可以自己改，第一次啟動時從安裝檔複製一份）
    輸出/      產出的字幕檔和影片
  暫存的影片與字型放在系統的快取資料夾。
測試時可以用環境變數 SUBTITLE_HOME 指定「文件/字幕工作室」的位置。
"""
import os, shutil, sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
APP = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))   # 隨程式附帶的檔案


def _documents():
    if sys.platform.startswith("win"):
        try:                                   # 真正的「文件」位置（可能被 OneDrive 搬走）
            import ctypes
            from ctypes import wintypes
            from uuid import UUID

            class GUID(ctypes.Structure):
                _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]
            u = UUID("FDD39AD0-238F-46AF-ADB4-6C85480369C7")
            g = GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))
            p = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p)) == 0:
                path = p.value
                ctypes.windll.ole32.CoTaskMemFree(p)
                return Path(path)
        except Exception:
            pass
    return Path.home() / "Documents"


def _cache():
    if sys.platform.startswith("win"):
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "SubtitleStudio"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "SubtitleStudio"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "SubtitleStudio"


if FROZEN or os.environ.get("SUBTITLE_HOME"):
    HOME = Path(os.environ.get("SUBTITLE_HOME") or _documents() / "字幕工作室")
    DATA = HOME / "專有名詞"
    OUT = HOME / "輸出"
    LEARN = HOME / "學習紀錄"
    CACHE = Path(os.environ["SUBTITLE_HOME"]) / ".cache" if os.environ.get("SUBTITLE_HOME") else _cache()
    WORK = CACHE / "work"
    FONTS = CACHE / "fonts"
else:
    HOME = APP
    DATA = APP / "data"
    OUT = APP / "輸出"
    LEARN = APP / "學習紀錄"
    WORK = APP / "work"
    FONTS = APP / "tools" / "fonts"
    CACHE = WORK


def prepare():
    """建立資料夾；專有名詞資料夾裡缺哪個檔案，就從程式附帶的版本補上（不覆蓋使用者改過的）。"""
    for d in (DATA, OUT, WORK, FONTS, LEARN):
        d.mkdir(parents=True, exist_ok=True)
    src = APP / "data"
    if src.resolve() != DATA.resolve() and src.is_dir():
        for f in src.glob("*.csv"):
            if not (DATA / f.name).exists():
                shutil.copy2(f, DATA / f.name)
