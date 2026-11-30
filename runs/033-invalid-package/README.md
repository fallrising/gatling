# 033 · 隔離無法解析的工作包

032 基準在解析 owner 工單正文時遇到 RecursionError，例外從 admit 傳出，該輪 tick 提早結束。033 在 issue_package 讀正文 JSON 的位置把解碼錯誤轉成工單拒絕原因。原有的批准決策、來源工單 outbox 與留言 ID 負責保存和去重。回覆告知 owner 修正 v1 工作包並新增 preflight 留言。

## 重跑與驗收

1. 在獨立 checkout 執行 `python3 -B -m unittest discover -v -s ops -p test_invalid_package.py`。使用臨時 verifier／development 隊列、兩張 owner 工單和 GitHub 替身；只對第一張工單正文注入解析例外。032 基準從 tick 傳出 RecursionError。
2. 核對首輪第一張決策為 rejected，第二張決策為 accepted、摘要已進 pending，maintenance 執行一次。修正第一張正文並重播兩張原留言，核對兩輪合計僅第一張收到一則 BLOCKED，且只有第二張產生 job。公開回覆提供下一步，省略原正文及解碼器內部資訊。
3. 在 hzv 執行 `python3 -B -m unittest discover -s ops` 與 `python3 -B -m unittest discover -s runs/005-queue-01`，分別通過 39 與 6 項。故障注入使用暫存資料，未向 GitHub 真實工單送出異常正文或產品工作。
4. 從 run.json 的 runtime_sha 執行 `ops/enable-development hzv 17` 部署，確認 mobile.timer 與 development.path 均 active，啟動一次 gatling-mobile.service 並讀回 Result=success。
