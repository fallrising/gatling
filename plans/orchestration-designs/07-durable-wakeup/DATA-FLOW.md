# 持久喚醒資料流

工單交易保留 checkpoint 與效果意圖。接收端另存生效收據，查回結果決定能否繼續。

```mermaid
flowchart TD
    W["wake：事件 ID、工單 ID"] --> I["local SQLite inbox 按事件去重"]
    I --> R["run 啟動短 worker，讀取 checkpoint 與 rev"]
    R --> T["單一交易：消費事件、rev 加一、記 outbox 意圖"]
    T --> Q["先向 receiver SQLite 查 effect key"]
    Q -->|明確缺少| A["apply：接收器按 key 套用提醒"]
    Q -->|已有相符效果| C["local 工單和 outbox 記 confirmed"]
    A -->|已回覆或查回相符| C
    A -->|回應與查回都失敗| M["manual，保留原鍵和證據"]
    Q -->|未知或不符| M
    C --> H["owner 可另行接受該 rev"]
```

[使用手冊](USER-GUIDE.md) · [系統設計](SDD.md)
