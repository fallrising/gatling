# 017 · 跨主機租約接手

沿用 016 的 SQLite 仲裁與固定工作，改由兩台 VPS 競爭。驗收同一租期只有一個成功 claim，逾時可接手，舊世代不能結案，最終一份效果與收據。工單入口的審查與修改另行驗收。

[跨主機重跑](steps.md) · [現況圖與設定盤點](../../docs/architecture.md)

## 工單路由試點

1. Claude Code（claude-opus-5-5）審查 mobile.py、015 worker 與既有流程圖。採納來源綁定、固定頻道歷史收據相容、精確標籤及 owner 過濾、分頁、關單後補送與共用去重狀態。既有 015 固定案例保留。
2. 先執行 `python3 -B -m unittest discover -s ops -p test_mobile.py`。在已初始化的 hzv 使用 `ops/enable-mobile-routing hzv 17` 安裝版本固定的 checkout 與 systemd drop-in，收據在 `~/.local/share/gatling/mobile-routing.tsv`。
3. 在 Gatling 以 owner 開新 issue，加標籤 `gatling:hzv`，各留一則 `status hzv` 和 `verify hzv`。核對兩個原留言 ID、兩張回執與固定頻道。測試後關閉該工單。
4. 暫停新工單探索時，從 drop-in 的 ExecStart 移除 `--discover` 後執行 `systemctl --user daemon-reload`。保持同一來源感知版本來排空既有工作。值班可從 mobile-routing.tsv、主機的 mobile/hzv-routes 與各工單的 outbox/sent 核對狀態。
