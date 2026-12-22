#!/bin/bash
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null; then
  echo "找不到 Python。請先到 https://www.python.org/downloads/ 下載安裝，裝好後再雙擊這個檔案。"; read -r; exit 1
fi
[ -x .venv/bin/python ] || { echo "第一次使用，建立執行環境…"; python3 -m venv .venv || { read -r; exit 1; }; }
.venv/bin/python tools/updater.py || { read -r; exit 1; }
.venv/bin/python tools/studio.py
