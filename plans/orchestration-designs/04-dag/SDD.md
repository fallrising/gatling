# 有界 DAG：編譯與續行協定

**元件與權威。** 編譯器 `build(graph.json)` 驗證節點 ID、`deps[]` 與 `argv[]`，以拓撲排序拒絕環，輸出含 `graphHash` 的計畫。SQLite `step(runId,nodeId,state,attempt)` 是排程權威；`accept(runId,owner)` 另存人工驗收，不由 worker 寫入。

**流程、競態與上限。** `resume(runId,graphHash)` 拒絕異版。排程器在同一交易查齊前驅 `succeeded` 後，條件更新 `pending→running`，由勝者呼叫假 CLI；若任一前驅 `failed/skipped`，則傳遞 `skipped`。worker 以 `finish(runId,nodeId,attempt,result)` 提交，舊代次不採計。崩潰留下 `running` 時，先按該代次查本機原子結果檔；缺檔則停待人工，不盲重跑。已成功節點不重派。每圖最多 12 點、兩點併行，每次呼叫限 5 秒；逾時終止子程序並停待確認。同額對照只替換放行規則。

| AC | fixture | 操作 | 可觀察預期 |
|---|---|---|---|
| AC1 | A↔B | 建置 | 回報環；零啟動 |
| AC2 | A→B、C；B、C→D | 令 B 失敗、C 成功 | D 為 `skipped`；無 D 啟動 |
| AC3 | A 成功已落盤 | kill 後續行 | A 啟動仍一次；未人工驗收 |
