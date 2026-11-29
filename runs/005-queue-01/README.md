# 005 同一 worker 處理兩筆工作包

以 004 的唯讀 verifier 為固定工作類型。驗收兩筆 dispatch 均有獨立收據，期間不重新部署；重送同一 ID 不重啟 Codex。這是功能驗收，不用以比較輪詢與事件的延遲。

## 派工、喚醒與收據

中控用既有授權 SSH 帳號向 hzv 的 enqueue 傳入 JSON。這是具登入權的內部實驗。工作包只有 id、kind、sha；kind 限 verify-handoff，sha 固定沿用 004。GitHub 保存規格及驗收，工作進度以主機持久目錄為準。每次接受新工作由中控確認授權。

以 ~/.local/share/gatling/005 作為獨立的固定 checkout。從根目錄先跑 python3 runs/005-queue-01/dispatch.py init，再將同目錄的 gatling-005.path 與 gatling-005.service 安裝到 ~/.config/systemd/user/，執行 systemctl --user daemon-reload 和 systemctl --user enable --now gatling-005.path。path 服務等待 pending 出現資料，oneshot worker 醒來後排空工作；順序按待處理 ID 排列。每個 dispatch 由既有 verifier 建立獨立工作目錄與 ephemeral Codex session。

從中控派送一份工作包，例如：

```sh
printf '%s\n' '{"id":"example-01","kind":"verify-handoff","sha":"60b91a865b41ab1c6370a6ec73657da20af1b80c"}' |
  ssh hzv 'python3 ~/.local/share/gatling/005/runs/005-queue-01/dispatch.py enqueue'
ssh hzv 'cat ~/.local/state/gatling/005/receipts/example-01'
```

enqueue 成功表示已持久接收，完成以 receipts/<id> 為準。斷線可重送同 ID。啟動後結果未知則留 BLOCKED 收據，人工或中控查證後才決定是否發新 ID。排障先查 systemctl --user status gatling-005.path 及 journalctl --user -u gatling-005.service。停用用 systemctl --user disable --now gatling-005.path；保留 jobs、started 與 receipts。升級先等 pending 清空、服務退出，再更新已核准 SHA 與 unit。

## 設計複核

Claude Opus 5.5 建議以持久入列、ID 去重、原子發布收據、排空合併的喚醒事件為先。本輪採納上述四點。004 對重複啟動有約束，因此對結果未知的舊 claim 結案為 BLOCKED。未測主機永久故障、跨機租約、順序保證或自動轉派。若需要多主機競爭取件與自動接管，再比較集中式 broker；引入時保留 dispatch 與收據格式。服務啟動頻率上限與長時間積壓的告警留待後續驗證。
