@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 字幕工作室（使用期間不要關閉這個視窗）

where py >nul 2>nul && (set PY=py -3) || (set PY=python)
%PY% --version >nul 2>nul || (
  echo 找不到 Python。請先到 https://www.python.org/downloads/ 安裝，安裝時勾選「Add python.exe to PATH」，裝好後再雙擊這個檔案。
  pause & exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo 第一次使用，建立執行環境…
  %PY% -m venv .venv || (pause & exit /b 1)
)
".venv\Scripts\python.exe" tools\updater.py || (pause & exit /b 1)
".venv\Scripts\python.exe" tools\studio.py
pause
