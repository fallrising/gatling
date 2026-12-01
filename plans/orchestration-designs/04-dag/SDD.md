# 有界 DAG：編譯與續行協定

**元件與權威。** 編譯器 `build(graph.json)` 驗證節點 ID、`deps[]` 與 `argv[]`，以拓撲排序拒絕環，輸出含 `graphHash` 的計畫。SQLite `step(runId,nodeId,state,attempt)` 是排程權威；`accept(runId,owner)` 另存人工驗收，不由 worker 寫入。

**流程、競態與上限。** `resume(runId,graphHash)` 拒絕異版。排程器在同一交易查齊前驅 `succeeded` 後，條件更新 `pending→running`，由勝者呼叫假 CLI；若任一前驅 `failed/skipped`，則傳遞 `skipped`。worker 以 `finish(runId,nodeId,attempt,result)` 提交，舊代次不採計。崩潰留下 `running` 時，先按該代次查本機原子結果檔；缺檔則停待人工，不盲重跑。已成功節點不重派。每圖最多 12 點、兩點併行，每次呼叫限 5 秒；逾時終止子程序並停待確認。同額對照只替換放行規則。

| AC | fixture | 操作 | 可觀察預期 |
|---|---|---|---|
| AC1 | A↔B | 建置 | 回報環；零啟動 |
| AC2 | A→B、C；B、C→D | 令 B 失敗、C 成功 | D 為 `skipped`；無 D 啟動 |
| AC3 | A 成功已落盤 | kill 後續行 | A 啟動仍一次；未人工驗收 |

## 接入任務隊列與 harness（整合待驗）

首個整合試點以一個就緒節點為工作，鍵取 runId、graphHash 與 nodeId。DAG 仍判定相依、skipped 與人工確認；整合模式把就緒意圖寫入 outbox 後，由 scheduler 認領，再經 05 adapter 啟動 harness。原本直接呼叫假 CLI 的路徑僅用於獨立試驗。DAG 依已採用的節點收據放行後繼，保留兩點併行與每次 5 秒上限。前次可能有未確認效果的節點仍進 waiting，查證或人工決定重試後才可再啟動。

驗收用菱形圖，讓一個可安全重算的分支由 A 過期、B 接手。兩個前驅的有效收據都到齊才可派出匯合節點，重放收據不再啟動它。另令 CLI 留下未知效果，應見 waiting、零次自動重跑，owner 可查看處置依據。[配對的 CLI adapter](../05-cross-cli/SDD.md)

帶不可重放動作時，啟動前先登記效果意圖；若 CLI 已啟動而 worker 在提交前崩潰，接手者只查證，啟動計數應維持一次。認領、產物提交、對帳與多機門檻見[共用執行契約](../../task-scheduler-lab/workflow-harness.md)。
