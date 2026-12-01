# Actor 房間實驗

從本目錄執行以下命令，需要 Python 3.10 以上及標準函式庫的 SQLite。

```sh
python3 -B -m unittest -v
python3 -B experiment.py
```

[規格](SDD.md)的建置、審查兩個角色各有獨立的整數狀態。每個房間使用一個資料庫檔與一個本機路由器。多個發送者可併發呼叫 `send(to, msg_id, kind, payload)`。安排單一排程執行緒呼叫 `serve()` 可持續處理訊息並在閒置時卸載，宿主用 `close()` 停止。離線軌跡用 `turn()` 執行一輪，或用 `drain()` 執行至無待處理訊息。

```python
from actor_room import Room

room = Room("migration.sqlite", "migration")
try:
    room.send("build", "report-1", "report", [{"to": "review", "amount": 7}])
    room.drain()
    room.accept("build", 1, "migration-owner")
finally:
    room.close()
```

這封信將建置計數加一，並將一封 `add` 放入審查收件箱。SQLite 在同一筆交易寫入來源游標、新值及所有寄件。重啟時以持久游標找出兩個角色各自的下一封信。每封信保留序號、內容與提交結果，供宿主核對與去重。外部 ID 與宿主從來源訊息產生的 ID 使用不同的編碼結構。

固定的合成 handler 只接收宿主指定的角色身分、自身值及訊息內容。`read`、`write` 指向其他角色時只回覆 `denied`。收件箱同 ID 異內容會停箱。寄件途中遇到容量不足會回滾本封的全部變更並交回排程；同封連敗三次後保留原游標並停箱。`accept` 以 owner 紀錄當下已提交的版本。

## 如何讀對照結果

八條固定軌跡各跑兩個模擬日，每條每組最多 1,000 封（含跨角色寄件）。兩組的唯一參數差異為 `unload`。每組每日排空後讓排程時鐘前進一秒，記錄快取中仍載入的角色數。第二日第一封送出前至該封 SQLite 提交後，以真實單調時鐘量一次延遲，包含入箱與提交 I/O。八條軌跡交替兩組的執行先後。輸出記錄每條的最終值、信件總數、逐封含回覆的 SHA-256 與原始量測。

[本輪結果](../../../runs/09-actor-room/comparison.json)可與重跑的狀態和信件摘要比對。常駐數的單位是角色，延遲會隨執行機器及檔案系統變動。
