# 028 · 批准後由 hzv 無人值守交付

問題是手機發出一次批准後，常駐 timer 和 worker 能否完成限定工種，並讓下一個對話只從 GitHub 接手。沿用 C002、83 個案例與已部署的 027 runtime，改變的是批准後的操作方式。中控負責事後查證與合併。

## 重跑與核對

1. 從已合併的來源 SHA 建立新 owner 工單，填入 v1 Python 函式工作包，填自己的工單號並加上唯一的 gatling:hzv 標籤。參考[本輪工作包](https://github.com/fallrising/gatling/issues/66)。
2. 留言 `preflight hzv`。核對主機、固定規格、驗收檔、入口、案例數與摘要，依該次授權新增回覆列出的精確批准命令。
3. 讓常駐 timer 對帳、path unit 啟動開發 worker。可關閉對話。從原工單收據前往交付 PR，核對來源 SHA、批准連結、包摘要、完整 head 和交付差異。
4. 以全新讀者身分只給工單連結，要求找回規格、批准與終態。若需要確認實際執行或排障，到 hzv 以 `python3 -B ops/console.py development DIGEST` 核對 started、execution、acceptance、workspace 與 finished。GitHub 的 PASS 是 worker 公開的結果。
5. 合併前核對交付 head 與收據一致。若回貼失敗，先核對本機保存的 head 和遠端效果，依既有 reconcile 流程處理。

此次從本機 started 到 finished 約 32 秒。按摘要查到一筆開始、一筆執行、一筆驗收與一筆終態，workspace 已回收。worker 自行開 Draft PR，之後由中控按授權合併。新對話從同一工單可追到規格、批准和 PR。固定入口、動態工單、實驗版本和 GitHub 證據見 run.json。
