# 031 · GitHub 已保存 PASS，回讀逾時

030 基準在暫存隊列和 GitHub 替身上產生了一則 PASS 與一則矛盾的 BLOCKED。031 在工作區已回收、worker 收據卻為 BLOCKED 時，先取得既有 worker 鎖並查證交付。自動路徑只讀 GitHub，驗證原批准、完整 head、驗收與唯一的 PR 和留言。結果存到 reconciled，原始逾時收據保留供覆盤。

| 觀察結果 | 自動處理 | 值班者可查 |
| --- | --- | --- |
| PR 或 PASS 暫時查不到、傳輸暫時失敗、鎖正忙 | 留待下次 tick；其他工作可繼續 | 在 hzv 執行 `python3 -B ops/console.py development DIGEST`，查看 readback_pending、workspace、result。若外部效果確實缺少，依既有手動 reconcile 流程驗證後補寫 |
| 唯一既有交付通過查證 | 將原收據位置補登到 reconciled；重播沿用原結果 | 操作台同時呈現原始 result 和 reconciled；重送批准可取得原 PASS |
| 留言、PR、head 或驗收內容矛盾 | 留下 quarantine，暫停該筆自動對帳 | 依 digest 查 quarantine 的 stage、error 及可用的 reason，核對原始證據 |
| 舊工作已完成 BLOCKED 回報 | 沿用既有終態 | 歷史回報需另行查證 |

## 重跑

1. 在獨立 checkout 執行 `python3 -B -m unittest discover -s ops -p test_pass_recovery.py`。測試透過真實 queue drain 與 maintenance，在 GitHub 替身的 PASS 寫入後讓第一次 GET 逾時，並測鎖競爭、暫時不可見、內容衝突與連續重播。預期唯一 PR、唯一 PASS、原始本機失敗收據及獨立的補登，且沒有新工作。
2. 在 Linux 執行 `python3 -B -m unittest discover -s ops` 與 `python3 -B -m unittest discover -s runs/005-queue-01`。本輪為 36 加 6 項。
3. 用 028/run.json 的 digest 在 hzv 建立臨時 state，複製 jobs、原批准與其 decisions 記錄、executions、acceptance、workspace receipt、worker receipt。只在副本將 result 替換成 BLOCKED: TimeoutExpired。限制 GitHub CLI 為唯讀 API，在副本執行 maintenance 兩次，再用 console.development_job 檢查 reconciled 等於原 PASS、readback_pending 為 false。本輪找回 #67 的交付 head 以及 #66 的原收據，核對了 83 案驗收證據。
4. 部署採既有 ops/enable-development。實機故障注入只在暫存副本，線上的 timer 與 development.path 另行檢查。
