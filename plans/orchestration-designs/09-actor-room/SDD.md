# Actor 房間：私有狀態與有序 mailbox

**元件與權威。** 本機房間路由器提供 `send(to,msgId,kind,payload)`；SQLite 按 actor 分配 `seq`，對 `(actorId,msgId)` 去重。`mail(actorId,seq,msgId,body)` 與 `state(actorId,lastSeq,value)` 是恢復權威。假 handler 只拿自身狀態與當前訊息，由宿主綁定身分，不暴露檔案或 DB；跨 actor 只能送訊息。

**協定與停止。** 每 actor 一個在途 handler，僅取 `lastSeq+1`；宿主以 `lastSeq` 條件更新，在同一交易提交新狀態與游標。worker 崩潰未提交則重讀同一則，已提交則跳過；handler 不做外部副作用。空箱閒置 1 秒卸載，路由器串行化喚醒與卸載，且在卸載前重查 mailbox，避免漏醒。每箱上限 1,000 筆待處理，滿則拒收；每輪最多 100 則或 2 秒，未完成交回排程；同則連敗三次停箱，不越序。`accept(actorId,lastSeq,owner)` 另記，不替代提交。同額對照只切換卸載。

| AC | fixture | 操作 | 可觀察預期 |
|---|---|---|---|
| AC1 | 初值 0、1,000 個 ID | 分兩批併發送；批間卸載 | 恢復後值 1,000；序號連續 |
| AC2 | 兩角色、建置值 7 | 審查嘗試直接讀寫建置 | 兩次拒絕；無值輸出、版本不變 |
