# 013 · Draft PR 已建立，收據遺失

沿用 012 的 C002 交付物；本輪從交付物已提交的邊界開始。唯一故障點在 GitHub 已接受 Draft PR、工單尚未收到收據的時刻。單一協調者依序處理同一工單。

驗收：新的程序只取工單編號與版本化腳本，找回唯一原 PR，核對完整 SHA，在工單回填收據。第二次接手須讀回同一則收據。任一識別條件不符即停止。

## 重跑步驟

1. 從受信任的 checkout 執行，使用有權操作此 repo 的 owner 帳戶。推送全新的 lab 分支，保留該次提交的完整 SHA。
2. 在同一 repo 建立 owner 工單，內文為 JSON，欄位為 `kind`（固定 `gatling-recovery-v1`）、`branch` 與 `sha`。實驗期間固定工單內容與分支 head。
3. 執行 `python3 runs/013-recovery/recovery.py publish-interrupt ISSUE`。結束碼 75 表示 Draft PR 建立成功後程序已退出。核對工單尚無收據。
4. 開新 session，只帶工單編號，執行 `python3 runs/013-recovery/recovery.py recover ISSUE`。再開一次並重跑，應依序顯示 posted、existing 與同一留言網址。
5. 完成驗收才提交結果、轉為 ready 並合併。若需要多個 worker 同時操作同一工單，須另測競爭寫入；本輪由一個協調者依序接手。
