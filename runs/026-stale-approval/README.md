# 026 · 預檢與核准之間的版本變動

同一張 owner 工單、同一主機、規格、入口與驗收，只改 source_sha。兩個版本均能通過預檢。送出第一版的摘要後，第二版內容必須造成永久拒絕；核對原工單的一則更正說明、雙方摘要、零入列與零執行。這次實驗授權至拒絕與對帳為止。

## 重跑與驗收

1. 建立新 owner 工單，使用唯一的 gatling:hzv 標籤。使用有效的 C002 工作包並將 issue 欄位設為該單號。
2. 從工單讀回 JSON，執行 ops/package.py preflight -，記下摘要 A。將 source_sha 改成另一個同樣包含這份規格及驗收的 main commit，讀回並重做預檢得到 B；兩次均預期 83 個案例。
3. 在同一工單只送一次 develop hzv A。依該留言 ID 核對 development/decisions 的 rejected、package_sha256=A、observed_package_sha256=B。
4. 對帳兩次。原工單應只有一張對應的 BLOCKED 回覆，說明哪個工作受影響、管理者下一步在哪裡確認、成功或失敗回到哪裡。兩個摘要都不應出現在 jobs、pending、started、executions、workspaces 或 receipts。
5. 單元測試另涵蓋將內容改回舊版後重讀原留言，以及對更新內容提交全新正確留言。本輪實機試驗停在拒絕，避免因驗證訊息格式而派生一筆產品交付。
