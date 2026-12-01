# Actor 房間：私有狀態與有序 mailbox

**元件與權威。** 本機房間路由器提供 `send(to,msgId,kind,payload)`；SQLite 按 actor 分配 `seq`，對 `(actorId,msgId)` 去重。`mail(actorId,seq,msgId,body)` 與 `state(actorId,lastSeq,value)` 是恢復權威。假 handler 只拿自身狀態與當前訊息，由宿主綁定身分，不暴露檔案或 DB；跨 actor 只能送訊息。

**協定與停止。** 每 actor 一個在途 handler，僅取 `lastSeq+1`；宿主以 `lastSeq` 條件更新，在同一交易提交新狀態與游標。worker 崩潰未提交則重讀同一則，已提交則跳過；handler 不做外部副作用。空箱閒置 1 秒卸載，路由器串行化喚醒與卸載，且在卸載前重查 mailbox，避免漏醒。每箱上限 1,000 筆待處理，滿則拒收；每輪最多 100 則或 2 秒，未完成交回排程；同則連敗三次停箱，不越序。`accept(actorId,lastSeq,owner)` 另記，不替代提交。同額對照只切換卸載。

| AC | fixture | 操作 | 可觀察預期 |
|---|---|---|---|
| AC1 | 初值 0、1,000 個 ID | 分兩批併發送；批間卸載 | 恢復後值 1,000；序號連續 |
| AC2 | 兩角色、建置值 7 | 審查嘗試直接讀寫建置 | 兩次拒絕；無值輸出、版本不變 |

**跨角色發信的崩潰窗口。** handler 只回傳新狀態及待寄訊息。宿主將來源狀態、lastSeq 及目的 mailbox 的 enqueue 同時寫進同一個本機 SQLite 交易。目的訊息以 (roomId,sourceActor,sourceMsgId,ordinal) 產生穩定 ID；同 ID 異內容停箱。交易提交前 kill 並重播，B 只收一封、A 的游標前進一次；提交後尚未喚醒 B 就 kill，恢復掃描仍可找到那封信，不再 enqueue。同房間的交易邊界僅涵蓋本機收件箱。

## 接入任務隊列與 harness（整合待驗）

以 actor 的下一則可消費訊息為一件工作，鍵取 roomId、actorId、seq、msgId 與輸入版本。每個 actor 最多派出 lastSeq+1，一個世代的 handler 只看該 actor 快照和當前訊息；重啟後可由新世代重算。handler 交回候選新狀態與待發訊息，宿主核對有效結果及游標，在同一房間交易內寫狀態、游標及目的 mailbox，然後才釋出下一序號。

驗收時讓同一 actor 的兩則訊息抵達，在第一則已產生候選、尚未套用時中斷。重播後來源游標只前進一次，目的端只見一封，下一則按序啟動；不同 actor 仍可並行。

認領、產物提交、對帳與多機門檻見[共用執行契約](../../task-scheduler-lab/workflow-harness.md)。
