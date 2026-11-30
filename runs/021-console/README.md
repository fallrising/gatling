# 021 · 操作台與協調者事件

固定資料來源為 hzv 上的真實工作狀態及 fallrising/gatling 的 GitHub 收據。使用 Python CLI 逐筆檢查 mobile 命令、單一權威的租約世代與開發工作包。以一張真實 PR 留言向 Grok 發出只讀確認，將實際可觀察的回覆、喚醒來源與回填收據分別記錄。

## 重播與補償

1. 在持有該筆工作狀態的服務帳戶上，從此版本的 Gatling checkout 執行以下查詢。手機入口為 GitHub 工單；這一輪提供 SSH 值班使用的 CLI。
2. 將原始命令留言編號傳給 `python3 -B ops/console.py mobile HOST COMMENT_ID`。程式讀取 GitHub 原命令、來源綁定、pending、開始／結束時間、本機收據、outbox、sent 及遠端回貼。現有指標與遠端不符會回報衝突。
3. 僅於本機 sent 遺失時加上 `--repair-sent`。同一工單鎖內核對唯一 owner 收據及完整內容、來源與 job，才補登本機指標。重跑顯示 repaired=false。新工作、遠端留言、既有不一致資料都需要獨立處置。
4. `python3 -B ops/console.py lease ~/.local/state/gatling/019/44/authority.sqlite 44` 重建 019 租約時間線。只讀 SQLite transaction 取同一份 snapshot。
5. `python3 -B ops/console.py development DIGEST` 讀取 020 的套件來源、工作區、執行／對帳證據。若需要補登 development 後段，用已部署版本 `python3 -B ops/package.py reconcile DIGEST`，等候 worker.lock 並核對已交付的完整 SHA。
6. 同一張 Draft PR 建立有識別碼的真實事件預檢，請 Grok 按現行權限回覆實際喚醒來源。核對 challenge 回覆、獨立工單上的 status 命令、該主機回填的唯一收據。由 shared owner 身分、本人轉貼、逾時、僅收件確認各自標註。

## 總體審查交接

下一個步驟是把最新版架構、安裝與來源、操作台、開發工作包、租約與授權邊界交給指定 Claude Code Opus 5.5 跨切面審查，將採納修正保存在獨立里程碑。

本輪將 challenge 發到 [PR #48](https://github.com/fallrising/gatling/pull/48#issuecomment-7273198576)。331 秒觀察窗結束時，PR 僅有原始測試留言，[#49](https://github.com/fallrising/gatling/issues/49) 尚無命令。端到端收件、派送、回貼及通知仍待確認，保留該 issue 以便後續補驗。[歷史 PR 自述](https://github.com/fallrising/gatling/pull/13#issuecomment-7258905288)與[#15 的能力描述](https://github.com/fallrising/gatling/pull/15#issuecomment-7270306687)可供對照。
