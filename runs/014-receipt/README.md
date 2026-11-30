# 014 · 已寫入收據，確認前中斷

沿用 013 的單一協調者、相同 PR 識別與收據格式。固定 C002 交付物。把故障點移到 GitHub 成功接受收據後、發布者讀回收據前。兩個全新程序都應傳回首次寫入的 comment ID，重試各自發出零次建立留言請求，最終只有一個 PR、一則收據。

## 重跑

1. 依 013 README 步驟 1、2 建立全新分支和 owner 工單，固定 delivery SHA。
2. 在該版本執行 `python3 runs/013-recovery/recovery.py publish-receipt-interrupt ISSUE`。預期退出 75。獨立查詢 PR 與工單留言，保留原始 comment ID。
3. 另開兩個 session，依序執行 `python3 -B runs/014-receipt/verify_retry.py ISSUE`。每次都實際執行 recover，只允許它既有的 gh GET 操作。核對兩次結果的 ID 及建立留言請求數。
4. 在最後的 run.json 記錄版本、結果、PR 與收據。驗收後才能更新分支、合併。

## 對話中斷時的交接

005 的 systemd path 在工作已持久入列後能啟動固定的 Codex verifier。014 的入口由協調者啟動。接手者從工單取得分支和版本，從該版本的 run.json、README、next.md 取得進度、驗收與下一步。需要沿用的人類決定應在工作交出去前寫入這些檔案；缺少會改變驗收的決定時，記入 human_decision 等 owner 回覆。授權資料與完整聊天留在原處。
