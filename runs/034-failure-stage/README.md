# 034 · 在工單與操作台定位開發失敗階段

owner 可在原工單的 BLOCKED 回覆和 hzv 的 development 操作台核對同一個 failure_stage。四個值是 generate（生成）、unittest（單元測試）、oracle（獨立驗收）、push（推送）。既有工作與其他位置的失敗允許階段留空。

## 程式與重跑方式

1. package.build 進入各階段前，用既有 workspace.save 原子保存 digest、階段及時間；成功退出就清空階段。如果子程序中斷，記錄保留最後進入且未確認完成的操作。推送的失敗標籤本身無法判定遠端是否已寫入，後續仍需核對遠端 head。
2. 報告器按 digest 讀取四個允許值，將標籤存入原有 outbox 後回貼來源工單。操作台以 `python3 -B ops/console.py development DIGEST` 查同筆 BLOCKED 工作。模型與命令輸出留在主機。
3. 在 checkout 執行 `PYTHONPATH=ops python3 -B -m unittest test_failure_stage`。以替身在四個操作各自報錯，另在成功驗收後的 git commit 報錯。比對操作台與工單，檢查本機錯誤哨兵沒有出現在回貼，連續兩次 maintenance 只發一則；commit 錯誤的階段應留空。
4. hzv 完整回歸使用 `python3 -B -m unittest discover -s ops` 及 `python3 -B -m unittest discover -s runs/005-queue-01`。CI 另在 GitHub runner 檢查 run.json 與隊列、批准、收據和操作台相關測試。PR 本文保存最後 head 的 CI 連結與合併依據。
