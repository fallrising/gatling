# 030 · 同一摘要再次收到批准

新留言先依既有規則核對 owner、主機、issue 和工作包摘要。若已存在同摘要的批准、工作或終態，worker 以新留言 ID 保存 duplicate 決策與當時的回覆。手機收到原批准與結果位置，既有工作按原流程執行或維持結案。舊工作沒有批准指標時保留原貌。有補登成功紀錄時採用補登結果。

## 重跑方式

1. Linux worker 上執行 `python3 -B -m unittest discover -s ops`。新增的測試在暫存目錄透過 mobile.reconcile 重播同一則新留言兩次，涵蓋 pending、首筆決策保存後尚未入列、PASS、BLOCKED、legacy 及補登 PASS。
2. 用 ops/enable-development 從已推送的 runtime 部署至 hzv。確認 timer 與 development.path 均 active。
3. 選取已有 PASS 的實驗工單。先核對工單正文摘要、標籤、原批准、交付 head、終態收據及本機的實際執行紀錄。對已關閉的實驗工單，僅於這次驗收期間重開。
4. 留下新的相同 develop 留言，對帳兩次。應只有一則針對新留言的狀態回覆，內含原批准和原 PASS 連結。本機決策應為 duplicate。比對驗收前後 jobs、started、executions、approvals、acceptance、receipts 內容一致、pending 為空、交付 head 相同。恢復工單原狀。
