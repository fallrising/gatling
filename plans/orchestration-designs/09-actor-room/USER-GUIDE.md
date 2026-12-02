# Actor 房間使用手冊

當建置與審查需要保有各自狀態、按收件順序接手工作，可用本實驗檢查一封信如何影響兩個角色。輸入是一個訊息 ID、目的角色、操作及內容。每個房間有自己的 SQLite 檔案；一個宿主負責排程，兩個內建 handler 以整數示範狀態改變。

## 從一封信開始

從 Gatling 根目錄執行。需要 Python 3.10 以上、標準函式庫的 SQLite 及可寫的暫存目錄。以下第一次開啟房間投遞同一個建置報告兩次，關閉後重新開啟同一個檔案，才讓排程器處理。

```sh
lab=plans/orchestration-designs/09-actor-room
work=$(mktemp -d)
PYTHONPATH="$lab" python3 -B - "$work/room.sqlite" <<'PY'
from actor_room import Room
from contextlib import closing
import sys

with closing(Room(sys.argv[1], "migration")) as room:
    message = [{"to": "review", "amount": 7}]
    print("seq", room.send("build", "report-1", "report", message))
    print("replay", room.send("build", "report-1", "report", message))

with closing(Room(sys.argv[1], "migration")) as room:
    room.drain()
    print([tuple(r) for r in room.db.execute(
        "SELECT actor,last_seq,value FROM state ORDER BY actor")])
    print("acceptances", room.db.execute("SELECT COUNT(*) FROM acceptance").fetchone()[0])
PY
```

預期兩次投遞都取得序號 1。排空後印出 `[('build', 1, 1), ('review', 1, 7)]` 和 `acceptances 0`。建置只處理一封，計數加一；審查收到建置轉出的加七指令。若要登記人工接受，可在房間開啟時以 `room.accept("build", 1, "migration-owner")` 登記當前版本。名稱由宿主提供，本機試驗信任呼叫者。

## 資料流

每個 actor 按序讀下一封信。來源狀態、游標及送給目的 actor 的信件同交易提交。[資料流圖](DATA-FLOW.md)

handler 在宿主內執行。寄到另一角色的信件具有從來源訊息及寄件次序衍生的識別碼。SQLite 提交前當機，來源狀態和寄件一起回滾；提交後尚未喚醒目的角色就當機，重開原房間會掃到已落盤的信。空箱閒置卸載的是記憶體狀態，資料庫保留游標與值。[路由器及交易實作](actor_room.py)

## 核對與處理異常

```sh
python3 -B "$lab/experiment.py" > "$work/comparison.json"
python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["summary"])' "$work/comparison.json"
python3 -B -m unittest discover -s "$lab"
```

固定八條軌跡在常駐與卸載兩組各處理 2,280 則訊息。16 次閒置取樣的常駐角色數加總分別為 24 與 0；本機 I/O 會影響第二日首封提交延遲。16 項專測包含併發、跨角色存取拒絕、兩個提交時點的程序中斷及醒來後重播。[既有對照收據](../../../runs/09-actor-room/comparison.json)

若同一訊息 ID 改了內容，房間會將該角色標為停止；連續三次處理失敗也會停箱。保留原資料庫並讀取 `state.stopped`、`last_seq` 與下一則 `mail`，找出衝突或阻塞原因。正常中斷可用相同檔案與房間 ID 重開並 `drain()`。正式多宿主協調及外部 CLI 仍須另驗。[整合設計](SDD.md)

## 業務邏輯與程式審查

- **Claude Code Opus 5.5** 核對角色的 seq 與持久化游標。重送同一 ID 但改 payload 時，`Room.send` 會讓該角色依規格停箱，目前沒有解除停箱的 API。我們重現另一角色仍能前進。交付方重試時必須保留原訊息 ID 與內容。
- **agy Neon** 核對 `Room.deliver` 將狀態更新與轉發放入同一交易，並指出關閉期間的送件行為。我們重現 `close()` 完成後呼叫 `send()` 會收到 SQLite 的資料庫已關閉錯誤。操作順序應為先停止送件，再關閉實例；併發、跨角色拒答與簽核另有專測。

本節核對的程式版本為 [6688cd6](https://github.com/fallrising/gatling/tree/6688cd6cc8b9fee2f1eef0f237fda18d82e6c039/plans/orchestration-designs/09-actor-room)。
