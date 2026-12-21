#!/bin/bash
cd "$(dirname "$0")"
VIDEO="$1"
if [ -z "$VIDEO" ]; then
  echo "請把影片檔拖進這個視窗，然後按 Enter："
  read -r VIDEO
  VIDEO="${VIDEO%\'}"; VIDEO="${VIDEO#\'}"; VIDEO="${VIDEO//\\ / }"
fi
if ! command -v python3 >/dev/null; then
  echo "找不到 Python。請先到 https://www.python.org/downloads/ 下載安裝。"; read -r; exit 1
fi
if [ ! -x .venv/bin/python ]; then
  echo "第一次使用，正在安裝需要的套件，約需幾分鐘…"
  python3 -m venv .venv && .venv/bin/python -m pip install -q faster-whisper opencc-python-reimplemented "av<16" || { read -r; exit 1; }
fi
echo
echo "這是哪個節目？"
echo "  1 明燈奇案   2 教主有約   3 股海戰神   4 女人邦 幫女人"
read -r -p "輸入數字後按 Enter：" N
case "$N" in 2) SHOW="教主有約";; 3) SHOW="股海戰神";; 4) SHOW="女人邦 幫女人";; *) SHOW="明燈奇案";; esac
.venv/bin/python tools/auto_subtitle.py "$VIDEO" --show "$SHOW"
echo; read -r -p "按 Enter 關閉視窗"
