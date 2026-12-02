# 07 · 讓提醒工單在中斷後恢復

這個實驗涵蓋兩種中斷時機，包括工單已記下進度但尚未送出提醒，以及提醒已送出但找不到回覆。每次 `run` 啟動一個短命子程序；兩個 SQLite 檔案分別保存工單與接收器效果。Linux、Python 3.11 以上及標準函式庫即可從 Gatling 根目錄執行。

## 在送出前中斷，再喚醒同一事件

```sh
lab=plans/orchestration-designs/07-durable-wakeup
work=$(mktemp -d)
python3 -B "$lab/durable.py" init "$work"
python3 -B "$lab/durable.py" wake "$work" failure-01 ci-01
python3 -B "$lab/durable.py" run "$work" failure-01 kill_before_send
python3 -B "$lab/durable.py" wake "$work" failure-01 ci-01
python3 -B "$lab/durable.py" run "$work" failure-01
python3 - "$work" <<'PY'
import sqlite3, sys
from pathlib import Path
root = Path(sys.argv[1])
with sqlite3.connect(root / "local") as db:
    print(db.execute("SELECT id,rev,checkpoint,status FROM ticket").fetchall())
    print("acceptances", db.execute("SELECT COUNT(*) FROM acceptance").fetchone()[0])
with sqlite3.connect(root / "receiver") as db:
    print("effects", db.execute("SELECT key FROM effect").fetchall())
PY
```

命令依次回報 `queued`、`killed`、`duplicate`、`confirmed`。`killed` 是注入的中斷，宿主已回收子程序。查詢應得到 `('ci-01', 1, 'failure-01', 'confirmed')`、零筆人工接受，以及唯一效果鍵 `ci-01:failure-01:0`。判讀時核對這三筆資料，才能確認事件只有一次進度更新、一次效果，而且仍待人審。

## 資料怎樣流動

工單交易保留 checkpoint 與效果意圖。接收端另存生效收據，查回結果決定能否繼續。[資料流圖](DATA-FLOW.md)

## 效果未知時保留原工單

下列命令沿用同一個目錄，另建 `ci-02`，讓接收器在實際套用後遺失回應，連查回也失敗。

```sh
python3 -B "$lab/durable.py" wake "$work" failure-02 ci-02
python3 -B "$lab/durable.py" run "$work" failure-02 lost_unknown
python3 -B "$lab/durable.py" run "$work" failure-02
python3 -B -m unittest discover -s "$lab" -v
```

兩次 run 都應回傳 `manual`。此時保留 `local` 與 `receiver` 並按原效果鍵查核，勿用新事件 ID 重送。若回傳 `busy`，代表 SQLite 競鎖，可在鎖釋放後喚醒原事件。實作只涵蓋本機短程序、固定接收器和本機具名接受；共用 scheduler 接手、真 CI 通知與實際人工反應仍待試驗。[故障與重播資料](README.md) · [十條固定軌跡的結果](../../../runs/07-durable-wakeup/replay.json)

## 業務邏輯與程式審查

- **Claude Code Opus 5.5** 核對 checkpoint、inbox 與 outbox 的交易邊界。程序在落盤後中斷時，已經算作一次處理，外部效果可能仍在等待。重播的 latency 量到首次 checkpoint；要看通知是否送達，還要查接收端效果和收據。
- **agy Neon** 核對 `dispatch` 先 lookup 再 apply，查回未知會停在 manual；`accept` 另要求 confirmed。試點沒有解除 manual 的 CLI。固定軌跡兩組各推進 10 個 checkpoint，均為 8 件確認、2 件待人工，這三種數字應分開讀。

本節核對的程式版本為 [6688cd6](https://github.com/fallrising/gatling/tree/6688cd6cc8b9fee2f1eef0f237fda18d82e6c039/plans/orchestration-designs/07-durable-wakeup)。
