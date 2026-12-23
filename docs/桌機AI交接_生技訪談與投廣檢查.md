# 桌機 AI 交接：生技訪談字幕與投廣檢查（2026-12-23）

桌機版字幕工作室：打開就會自動合併新詞和新規則，不用重新安裝。新規則（highlight→Pipeline、kDa、數字寫法如 8成／第3天／24小時／6個月／10%／1年／132億）都只提示，要你按接受才會改。

## 貼給桌機 Claude
```
請先 git pull 字幕庫，讀 AGENTS.md 和 docs/SOP_校對規則.md 的「企業訪談／醫藥生技影片」。
接著我會給你 SRT。請分兩份清單回我，每一項附時間碼和原句：
1. 字幕錯字與寫法：不確定是不是聽錯的標【待確認】，不要猜，不要改數值。
2. 投廣風險：照 SOP 的表分類，給刪改建議；只提示，不要直接改 SRT。
我確認後才輸出修正版 SRT，時間碼不動。repo 是公開的，客戶名稱和檢查表不要上傳。
```

## 貼給桌機 Codex
```
請先 git pull 字幕庫，讀 AGENTS.md 和 docs/SOP_校對規則.md 的「企業訪談／醫藥生技影片」。
你的工作是覆核，不是改檔：
1. 跑 python3 tools/rules_lint.py 和 python3 tools/corpus_test.py，回報結果（corpus_test 有 3 處使用者同意的例外）。
2. 對新增的 highlight→Pipeline、kDa 規則和 tools/numfmt.py 數字規則想反例，找出會誤中的句子。
3. 看投廣風險表有沒有漏掉的類型或過度標記。
不要推 GitHub；意見交給使用者轉給 Claude。repo 是公開的，客戶資料不要寫進去。
```
