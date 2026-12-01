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

兩棵子樹同時要求修改 shared/interface.json 時，整合者分別試用兩個候選版本，記下各自破壞的消費者並保留 patch。報告以奈秒分列規劃、整合與衝突返工時間；返工計時涵蓋試套替代版本與找出不相容消費者。

pool.json 已生成後，可用 `python3 swarm.py <輸出目錄> --resume-integration` 接續整合。已有 outbox 的項目須以 submit_id 查回相符回執；狀態未知即停止新匯出，保留 unknown_submit_id 供查核。完整與部分結果的 CLI 退出碼均為 0，全局衝突或匯出未知為 1。
