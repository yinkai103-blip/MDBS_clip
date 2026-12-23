# PyInstaller 設定：python -m PyInstaller packaging/studio.spec（在 repo 根目錄執行）
import sys
from PyInstaller.utils.hooks import collect_all

ROOT = SPECPATH + "/.."
datas = [
    (ROOT + "/tools/subtitle_editor.html", "tools"),
    (ROOT + "/tools/update_config.json", "tools"),
    (ROOT + "/data", "data"),
    (ROOT + "/manifest.json", "."),
]
binaries, hidden = [], ["auto_subtitle", "paths", "roughcut", "dbsync", "learn", "numfmt", "numpy", "certifi"]
for pkg in ("faster_whisper", "ctranslate2", "opencc", "imageio_ffmpeg", "av", "tokenizers", "onnxruntime"):
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hidden += h

a = Analysis([ROOT + "/tools/studio.py"], pathex=[ROOT + "/tools"], binaries=binaries, datas=datas,
             hiddenimports=hidden, excludes=["tkinter", "matplotlib", "torch", "IPython"])
pyz = PYZ(a.pure)
mac = sys.platform == "darwin"
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="SubtitleStudio",
          console=not mac, upx=False, icon=ROOT + "/packaging/icon.ico")
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="SubtitleStudio")
if mac:
    app = BUNDLE(coll, name="字幕工作室.app", bundle_identifier="tw.mdbs.subtitlestudio", icon=ROOT + "/packaging/icon.icns",
                 info_plist={"CFBundleDisplayName": "字幕工作室", "CFBundleName": "字幕工作室",
                             "NSHighResolutionCapable": True, "LSMinimumSystemVersion": "12.0",
                             "NSDocumentsFolderUsageDescription": "字幕工作室會在「文件」裡建立「字幕工作室」資料夾，放專有名詞和輸出的檔案。"})
