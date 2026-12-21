@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 自動上字幕
set "VIDEO=%~1"
if "%VIDEO%"=="" (
  echo 請把影片檔拖到這個檔案的圖示上，或把影片拖進這個視窗後按 Enter。
  set /p VIDEO=影片：
)
set VIDEO=%VIDEO:"=%

where py >nul 2>nul && (set PY=py -3) || (set PY=python)
%PY% --version >nul 2>nul || (
  echo 找不到 Python。請先到 https://www.python.org/downloads/ 安裝，安裝時勾選「Add python.exe to PATH」。
  pause & exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo 第一次使用，正在安裝需要的套件，約需幾分鐘…
  %PY% -m venv .venv || (pause & exit /b 1)
  ".venv\Scripts\python.exe" -m pip install -q faster-whisper opencc-python-reimplemented "av<16" || (pause & exit /b 1)
)

echo.
echo 這是哪個節目？
echo   1 明燈奇案   2 教主有約   3 股海戰神   4 女人邦 幫女人
set /p N=輸入數字後按 Enter：
set SHOW=明燈奇案
if "%N%"=="2" set SHOW=教主有約
if "%N%"=="3" set SHOW=股海戰神
if "%N%"=="4" set SHOW=女人邦 幫女人

".venv\Scripts\python.exe" tools\auto_subtitle.py "%VIDEO%" --show "%SHOW%"
pause
