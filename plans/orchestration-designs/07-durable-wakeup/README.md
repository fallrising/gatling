# 實驗 07 · 持久工單與事件喚醒

重放假 CI 的失敗事件，觀察程序退出後是否重算 checkpoint、重送提醒，以及何時需要人介入。可在 Linux 使用 Python 3.11 以上執行。工單與接收器各有一個本機 SQLite 檔案。

## 重現一筆中斷

在本目錄執行以下命令。第一次 run 會印出 `killed`，重播同一事件依序得到 `duplicate`、`confirmed`。此時 rev 為 1，接收器有一筆效果，acceptance 表仍為空。

```sh
lab_dir=$(mktemp -d)
python3 durable.py init "$lab_dir"
python3 durable.py wake "$lab_dir" failure-01 ci-01
python3 durable.py run "$lab_dir" failure-01 kill_before_send
python3 durable.py wake "$lab_dir" failure-01 ci-01
python3 durable.py run "$lab_dir" failure-01
```

可用 SQLite 查詢 `local` 的 `ticket`、`outbox` 和 `acceptance`，以及 `receiver` 的 `effect` 與 `call`。要重現 AC2，可另建工單並在首次 run 指定 `lost_unknown`。重播仍會回傳 `manual`。若 owner 審過已確認的效果，另行執行 `python3 durable.py accept "$lab_dir" ci-01 1 OWNER`。這是本機具名操作，身分由呼叫者提供。

## 中斷與狀態

- `wake` 以事件 ID 去重。重用同一 ID 指向不同工單會報錯。事件 ID 若以連字號開頭，可在子命令後放入參數分隔符，例如 `python3 durable.py run -- "$lab_dir" --help`。
- 每次 `run` 啟動一個有五秒上限的子程序，處理指定的一筆事件後退出。它讀取上一個 checkpoint，以 rev 條件在同一交易消費事件、更新 checkpoint、記錄待送效果。競寫失敗回傳 `conflict` 或 `busy`，保留未消費事件供後續喚醒。
- `waiting_effect` 表示 checkpoint 已落盤，尚有待確認效果。派送先取得本機 SQLite 的排他寫鎖，再依鍵查回並比對 payload。在預設 journal 模式下，若其他讀者持鎖超過 250 毫秒，這次派送回傳 `busy`，保留 pending outbox，接收器呼叫次數為零。排他鎖僅持有至本機派送交易結束。接收器以鍵為主鍵，在獨立交易套用效果。若程序在接收器提交後退出，下一次重播先查回既有效果。
- `manual` 表示查回失敗或結果不符，後續事件留在 inbox，等待人工調查。每鍵每 run 最多一次送出及兩次查回。父程序逾時會終止並回收子程序，回報 `timeout`，後續重播由喚醒來源決定。
- `confirmed` 表示接收器效果已確認。owner 的接受另存於 `acceptance(ticketId, rev, owner)`，可逐版追查。

## 重跑比較

```sh
python3 -B -m unittest -v
python3 -B replay.py
```

兩組各從空資料庫開始，共用十條固定 CI 軌跡、故障時點、派送與接受邏輯。每組涵蓋兩日虛擬時間，上限 40 次短 run、人工 30 分鐘。定時組每 72 分鐘掃描一次，共 40 次。入列組每次投遞喚醒一次，含重播共 15 次。比較計入故障與重播，空跑指該次無可處理的投遞。處理延遲從事件首次到達算到首次 checkpoint 提交，以模擬分鐘記錄。人工操作為零，提醒疲勞仍需真人評估。

| 喚醒來源 | 短 run | 空跑 | 處理延遲中位數 | 最長 |
| --- | ---: | ---: | ---: | ---: |
| 定時掃描 | 40 | 25 | 52.5 分鐘 | 71 分鐘 |
| 事件入列 | 15 | 0 | 0 分鐘 | 0 分鐘 |

每組均推進 10 個 checkpoint、送出 9 次，接收器各有 9 筆效果。8 件確認、2 件待人工、0 件 owner 接受。兩件待人工分別為送出前查回失敗，以及套用後失聯且無法查回。入列組在事件到達的同一模擬分鐘執行。實測範圍限於本機替身與固定軌跡。[逐筆重放結果](../../../runs/07-durable-wakeup/replay.json)
