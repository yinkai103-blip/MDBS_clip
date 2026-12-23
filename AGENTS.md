# 財商名人堂 字幕專有名詞庫 — 給 Codex 的交接說明

## 這個資料夾是什麼
財商名人堂 YouTube 頻道的字幕校對資料庫，依節目分類：明燈奇案、教主有約、股海戰神、女人邦 幫女人。

| 檔案 | 內容 | 欄位 |
| --- | --- | --- |
| `data/programs.csv` | 節目 × 老師 × 編修重點 | 節目, 代表老師／來賓, 語境特徵, 字幕編修重點 |
| `data/glossary.csv` | 中英專有名詞對照 | 類別, 適用節目, 繁體中文慣用語, 英文／縮寫, 字幕呈現與校對提醒 |
| `data/asr_fixes.csv` | ASR 同音錯字正則表 | 節目, 尋找（Regex）, 取代為, 處理方式(auto/confirm), 說明 |
| `tools/check_subs.py` | SRT 掃描與自動修正 | `python3 tools/check_subs.py 字幕.srt --show 節目 [--fix 輸出.srt]` |
| `docs/SOP_校對規則.md` | 校對流程與 LLM Prompt | — |
| `tools/auto_subtitle.py` | 自動上字幕：Whisper 辨識影片→繁體 SRT，先餵節目專有名詞，再套 auto 錯字規則 | 命令列版；一般人用下面的字幕工作室 |
| `tools/studio.py` | 字幕工作室（本機伺服器）：上傳影片、產生字幕、輸出 SRT 與燒好字幕的 MP4 | 一般人雙擊根目錄 `字幕工作室_Windows.bat`／`字幕工作室_Mac.command` |
| `tools/subtitle_editor.html` | 字幕工作室介面；單獨開啟時是網頁版（只能修改與輸出 SRT） | 由 studio.py 提供，也可雙擊開啟 |
| `docs/使用說明.md` | 給一般使用者的操作說明（含截圖） | — |

## 進行中的討論
- **字幕資料庫策略（三個 AI 一起討論）**：請讀 `docs/AI協作討論.md`，照開頭的步驟在最下面加一段意見。整體規劃與圖解在 `docs/字幕資料庫_學習循環規劃.md`。
- 新手介面改版：請讀 `docs/給Codex_介面改版討論.md`，把意見寫在該檔最下面。

## 任務：字幕專有名詞增加歸檔
1. 新增專有名詞時，寫進 `glossary.csv`，填「適用節目」（全頻道寫「共通」，否則寫節目全名，與 `programs.csv` 一致）。
2. 該詞若有 ASR 常見誤聽，同時在 `asr_fixes.csv` 加一列正則。
3. 為每位老師建專屬詞表（本名、別稱、APP／軟體名、主攻市場）。老師名單見 `programs.csv`。人名與軟體名的寫法只能取自節目說明欄或官方資料，查不到就標【待確認】，不可自行猜。
4. 《股海戰神》目前沒有專屬錯字規則，可優先補。

## 規則（必須遵守）
- CSV 一律 UTF-8 with BOM（`utf-8-sig`），保持現有欄位順序。
- 繁體中文；中英之間不加空格（`K棒`、`券商API`）；縮寫大寫（ETF、API、LLM、P/E）。
- 錯誤寫法本身是真實詞的，`處理方式` 必須是 `confirm`，不可設 `auto`。已知例子：回車、造勢、正交、本利比（存股真實指標）、股再（會誤中「個股再漲」）、付利（「付利息」）、顧盤。
- 正則裡英文縮寫的邊界用 `(?<![A-Za-z])…(?![A-Za-z])`，不要用 `\b`：Python 把中文字當成 word 字元，`\b` 在「券商api串接」裡會失效。
- 大小寫統一的規則放在 `asr_fixes.csv` 最後（執行順序：同音錯字 → 大小寫 → 標點）。
- 不刪除或改寫現有列，除非是修正錯誤；有疑問就加說明而不是刪。

## 改完要驗證
```bash
python3 -c "import csv,re;[re.compile(r['尋找（Regex）']) for r in csv.DictReader(open('data/asr_fixes.csv',encoding='utf-8-sig'))];print('regex ok')"
python3 tools/check_subs.py <測試.srt> --show 明燈奇案
```
確認每條新正則不會誤傷正常句子（寫一兩句含正確用語的測試字幕跑過）。

## 發新版（使用者會自動更新）
1. 改好檔案、驗證過。
2. `python3 tools/make_manifest.py "這次改了什麼"`：重算 `manifest.json`（版本號＋SHA-256）。沒有跑這步，使用者不會收到更新。
3. commit 並 push 到 main。使用者下次雙擊啟動檔時，`tools/updater.py` 會從 `tools/update_config.json` 指定的 repo 下載有變的檔案。
4. GitHub Actions 會自動建立 Release：`subtitle-studio.zip`（免安裝版）、`SubtitleStudio-Setup.exe`（Windows，PyInstaller＋Inno Setup，見 `packaging/`）、`SubtitleStudio-mac.dmg`（Apple 晶片）。打包時會跑 `--selftest`。
- 安裝版的資料位置由 `tools/paths.py` 決定：專有名詞在「文件/字幕工作室/專有名詞」、輸出在「文件/字幕工作室/輸出」。安裝版不會自己換檔案，只在畫面上提示有新版。
- 啟動檔（.bat / .command）不在自動更新範圍；要改它們，請使用者重新下載整包。
- 新增 Python 套件：改 `tools/make_manifest.py` 的 `REQUIREMENTS`，updater 會自動補裝。
