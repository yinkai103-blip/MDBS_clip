# 財商名人堂 字幕專有名詞庫 — 給 Codex 的交接說明

## 這個資料夾是什麼
財商名人堂 YouTube 頻道的字幕校對資料庫，依節目分類：明燈奇案、教主有約、股海戰神、女人邦 幫女人。

| 檔案 | 內容 | 欄位 |
| --- | --- | --- |
| `data/programs.csv` | 節目 × 老師 × 編修重點 | 節目, 代表老師／來賓, 語境特徵, 字幕編修重點 |
| `data/glossary.csv` | 中英專有名詞對照 | 類別, 適用節目, 繁體中文慣用語, 英文／縮寫, 字幕呈現與校對提醒 |
| `data/asr_fixes.csv` | ASR 同音錯字正則表 | 節目, 尋找（Regex）, 取代為, 處理方式(auto/confirm), 說明 |
| `data/teachers.csv` | 老師／來賓名單 | 老師, 別名, 常上節目（多個用「、」）, 主攻主題, 專屬用語, 常見誤聽, 寫法來源 |
| `data/learned/` | 各台電腦收上來的學習紀錄（改了哪些字） | 見該資料夾 README |
| `data/corpus/` | 校對好的字幕＋`陷阱句.txt`（誤傷測試的標準答案） | 見該資料夾 README |
| `tools/learn_stats.py` | 照門檻算出「可收成待確認的新詞」「可升級 auto 的規則」、新來賓 | `python3 tools/learn_stats.py [紀錄資料夾…]` |
| `tools/corpus_test.py` | 誤傷測試：陷阱句＋校對好的字幕，auto 規則一處都不能改動 | 有改動時結束碼 1 |
| `tools/rules_lint.py` | 規則衝突檢查：重複、互相打架、疊加、連鎖 | 有「錯誤」時結束碼 1 |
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

## 適用範圍（「適用節目」「節目」欄）
- `共通`、節目全名、或 `老師:名字`（例如 `老師:阿魯米`）。多個用「、」分開。
- 使用者在 AI 處理時選節目＋最多 2 位老師，只會套用「共通＋該節目＋選到的老師」的詞與規則。

## 上傳學習紀錄（使用者說「上傳學習紀錄」或「整理詞庫」時先做）
1. 學習紀錄有兩個來源，**每次兩個都要讀**：詞庫管理員自己電腦的「文件/字幕工作室/學習紀錄」，以及其他人傳來、放在「文件/字幕工作室/收到的學習紀錄/」底下的資料夾（一人一個或一週一個）。免安裝版是程式資料夾裡的「學習紀錄」。
2. `影片_*.json`、`檢查紀錄_*.jsonl` 複製到 `data/learned/`（同名覆蓋；jsonl 用附加、去掉重複行）。
3. `學習紀錄/字幕/*.srt` 和同名 `.json` 複製到 `data/corpus/`。**repo 是公開的**：複製前問使用者有沒有不能公開的影片。
4. commit「上傳學習紀錄：N 支影片」並推上 main。

## 整理詞庫（學習紀錄 → 規則）
1. 跑 `python3 tools/learn_stats.py`，它會照下面的門檻列出候選。同一組 from→to 要在 **2 支以上影片、不同天** 出現才算數。`檢查紀錄` 的 `rule` 欄是規則代號（`範圍｜正則`），`video` 是影片代號。
2. 換行、刪句、標點、整句改寫不學（工作室已先濾掉，仍要看上下文確認）。
3. 人名、APP 名：只能取自官方資料或節目說明，查不到就在 `teachers.csv` 寫【待確認】。`檢查紀錄` 裡 `kind=guest` 是新來賓，整理時問使用者要不要加進名單。
4. 新規則一律 `confirm`（收成候選的門檻見第 1 步：2 支不同影片、不同天）。**升級 `auto`（使用者 2026-12-23 決定）**：同一條規則（同一個正則、同一個適用範圍）在 **5 支不同影片命中，而且每次都被接受**。沒命中的影片不算。期間只要有一次「略過」或反向修正，就歸零、維持 `confirm`，並把那句加進 `data/corpus/陷阱句.txt`。還要**誤傷測試通過**（第 6 步）才能改成 `auto`。正則或範圍一改，重新計數。5 支都來自同一位老師或同一個節目時，`auto` 只能用在那個範圍；要升成「共通」，至少要跨 2 個節目或 2 位老師。常被略過的規則，改回 `confirm` 或刪除前先問使用者。
5. 適用範圍：只有某老師會講的詞寫 `老師:名字`，某節目才有的寫節目名，其他寫 `共通`。
6. 跑 `python3 tools/corpus_test.py`（誤傷測試，必須 0 處）、`python3 tools/rules_lint.py`（衝突檢查，必須 0 個錯誤；「注意」要看過）和下面的驗證。有人按「略過」的句子，加進 `data/corpus/陷阱句.txt`。
7. 用 3～5 行中文告訴使用者：新增幾條、升級幾條、待確認哪些。然後照「發新版」推上去。各台電腦下次打開工作室會自動合併（只加新詞，不蓋掉使用者自己改的）。

## 每批紀錄（寫在 `docs/AI協作討論.md` 最下面）
開工時寫一行，收工時補完。同一時間只能有一批是「進行中」。
```
批次 2026-12-30-01｜負責人 桌機 Claude｜範圍 共通＋教主有約｜基準 commit abc1234｜狀態 進行中
驗證 陷阱句 N 句、定稿 SRT N 支、誤傷 N 處、衝突 N 項｜決策 使用者同意的變更、待確認的規則或範圍｜發佈 新版 commit 與版本
```
狀態依序是：進行中 → 待使用者確認 → 已發佈。

## 規則（必須遵守）
- CSV 一律 UTF-8 with BOM（`utf-8-sig`），保持現有欄位順序。
- 繁體中文；中英之間不加空格（`K棒`、`券商API`）；縮寫大寫（ETF、API、LLM、P/E）。
- 錯誤寫法本身是真實詞的，`處理方式` 必須是 `confirm`，不可設 `auto`。已知例子：回車、造勢、正交、本利比（存股真實指標）、股再（會誤中「個股再漲」）、付利（「付利息」）、顧盤、聽損（聽力受損）、算利（「計算利息」）。
- 正則裡英文縮寫的邊界用 `(?<![A-Za-z])…(?![A-Za-z])`，不要用 `\b`：Python 把中文字當成 word 字元，`\b` 在「券商api串接」裡會失效。
- 大小寫統一的規則放在 `asr_fixes.csv` 最後（執行順序：同音錯字 → 大小寫 → 標點）。
- 不刪除或改寫現有列，除非是修正錯誤；有疑問就加說明而不是刪。

## 改完要驗證
```bash
python3 -c "import csv,re;[re.sub(r['尋找（Regex）'],r['取代為'],'') for r in csv.DictReader(open('data/asr_fixes.csv',encoding='utf-8-sig'))];print('regex ok')"
python3 tools/rules_lint.py      # 衝突、重複、「取代為」群組寫錯
python3 tools/corpus_test.py     # 陷阱句＋校對好的字幕
python3 tools/check_subs.py <測試.srt> --show 明燈奇案
```
確認每條新正則不會誤傷正常句子（寫一兩句含正確用語的測試字幕跑過）。

## 發新版（使用者會自動更新）
1. 改好檔案、驗證過。
2. `python3 tools/make_manifest.py "這次改了什麼"`：重算 `manifest.json`（版本號＋SHA-256）。沒有跑這步，使用者不會收到更新。
3. commit 並 push 到 main。使用者下次雙擊啟動檔時，`tools/updater.py` 會從 `tools/update_config.json` 指定的 repo 下載有變的檔案。
4. GitHub Actions 會自動建立 Release：`subtitle-studio.zip`（免安裝版）、`SubtitleStudio-Setup.exe`（Windows，PyInstaller＋Inno Setup，見 `packaging/`）、`SubtitleStudio-mac-intel.dmg`（Mac，Apple 晶片透過 Rosetta 執行；Apple 晶片原生版暫停）。打包時會跑 `--selftest`。
- 安裝版的資料位置由 `tools/paths.py` 決定：專有名詞在「文件/字幕工作室/專有名詞」、輸出在「文件/字幕工作室/輸出」。安裝版不會自己換檔案，只在畫面上提示有新版。
- 啟動檔（.bat / .command）不在自動更新範圍；要改它們，請使用者重新下載整包。
- 新增 Python 套件：改 `tools/make_manifest.py` 的 `REQUIREMENTS`，updater 會自動補裝。
