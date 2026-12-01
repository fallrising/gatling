# 執行 08-swarm

在本目錄用 Python 3.9 以上版本、Linux 或 macOS 執行。每次新實驗使用一個尚未存在的輸出目錄。

```sh
python3 swarm.py /tmp/swarm-flat --mode flat
python3 swarm.py /tmp/swarm-tree
python3 swarm.py /tmp/swarm-low --budget 10
python3 swarm.py /tmp/swarm-crash --crash t1
python3 swarm.py /tmp/swarm-conflict --conflict
python3 -B -m unittest -v
```

兩個基線共用 tasks.jsonl、三個工位和 100 單位預算。平面規劃由根直接產生葉任務。兩層規劃先按 repo 名稱排序對半分派，每個子規劃者只讀自己的任務。schedule.json 記錄固定依賴序、路徑權屬、基底摘要及契約版本。相同路徑的工作串行取件，各自在 candidates/ 產生 JSON 檔案替換 patch。

每個活躍工位每 tick 執行一個合成工作單位，協調者須先為該任務預留完整的六個單位。pool.json 記錄每個 tick 實際派工的任務、崩潰原因與預算。worker 中途失敗會釋回未使用額度，依賴該工作的任務留待處理。

整合者將候選依序套至共同基底，將組裝結果寫入 results/assembled.json。全局 fixture 通過後才建立各筆 outbox 與本地服務回執，提交狀態以 results/integration-report.json 為準。該檔的 done 與 pending 可在低預算時直接查閱。簽核檔 acceptance.json 供人另行填寫。

平面與兩層規劃都按排程中的寫入任務辨識共用路徑。例如 t1、t5 都會寫入 shared/interface.json，整合者等到兩份候選齊備才處理該路徑。若預算耗盡或其中一位 worker 崩潰，報告的 `held_paths` 會列出缺席的任務。該路徑的候選和依賴它的工作留在 pending，其餘通過檢查的工作仍可提交。兩份候選不相容時，整合者保留兩份 patch，記錄各版本會破壞的消費者。報告以奈秒分列規劃、整合與衝突返工時間。

pool.json 已生成後，可用 `python3 swarm.py <輸出目錄> --resume-integration` 接續整合。整合者先逐筆核對 outbox 與服務回執，再開始新的匯出。回執未知時，報告列出 `unknown_submit_id`。若已取件的候選內容被改寫、產生不同的提交 ID，報告會將原 ID 列入 `changed_submit_ids`，保留已有回執的提交並停止匯出。還原原候選並查回相符回執後，可再次執行同一命令。候選缺檔、截斷或 patch 格式錯誤時，整合者會更新報告，在 `candidate_errors` 以任務 ID 列出原因，並保留上次組裝結果。此時 `global_fixture` 為 null；有回執待查時狀態為 `export_unknown`，其餘為 `candidate_invalid`。歷史提交依已核對的回執列入 done。完整或部分結果退出碼為 0，全局衝突、候選異常或匯出未知為 1。
