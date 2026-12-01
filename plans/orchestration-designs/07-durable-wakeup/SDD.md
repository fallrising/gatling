# 持久工單：短 run 與效果確認協定

**元件與權威。** SQLite 保存 `ticket(id,rev,checkpoint,status)`、`inbox(eventId,ticketId)`、`outbox(key,payload,status)`。`wake(eventId,ticketId)` 去重；worker 讀 checkpoint，以 `rev` 條件更新，在同一交易消費事件、推進 checkpoint、記錄 outbox。競爭者提交失敗即退出；無事件時不持有 worker。

**送出與停止。** `key=ticketId:eventId:effectIndex`。outbox 只保證本地原子記錄；假接收器以鍵唯一約束把去重與套用效果同交易落盤，是效果權威。派送前先 `lookup(key)`：已套用就對帳，明確不存在才 `apply(key,payload)`；送出失聯則查回，未知即停待人工。成功只標效果已確認，`accept(ticketId,rev,owner)` 另記人類接受。每 run 限 5 秒、一筆事件；每鍵每 run 最多一次送出及兩次查回。逾時或未能確認就停止，不自旋。同額對照只替換喚醒來源。

| AC | fixture | 操作 | 可觀察預期 |
|---|---|---|---|
| AC1 | 已落盤 checkpoint/outbox | 送出前 kill，重啟後重播事件 | 不重算 checkpoint；接收器僅一筆效果 |
| AC2 | 套用後回覆遺失，查回不可用 | 注入故障並觀察派送 | 不補送；停待人工；無完成或接受紀錄 |

## 接入任務隊列與 harness（整合待驗）

一筆可處理的 inbox 事件喚醒一個短回合，鍵取 ticketId 與 eventId，派工時固定預期 rev、checkpoint 與輸入摘要。重播同一事件不得因讀到較新的 rev 再生一單；若版本已前進，先查原事件收據，衝突留待協調。harness 交回下一個 checkpoint 與效果意圖，宿主消費有效結果時，才在同一交易推進 rev、消費事件與記錄 outbox。沒有事件就不佔 worker。

驗收時在 scheduler 接受結果後、工單套用前中斷，重啟後重播收據。checkpoint 前進一次、效果鍵只建一次；外部查回未知時維持待確認，空閒 worker 可服務另一工單。

認領、產物提交、對帳與多機門檻見[共用執行契約](../../task-scheduler-lab/workflow-harness.md)。
