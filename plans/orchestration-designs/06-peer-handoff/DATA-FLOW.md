# 同儕交接資料流

兩端收件紀錄分別去重與排序。雙方確認同一版本才能產生交接證書。

```mermaid
flowchart TD
    A["alpha 和 beta 各自投票：topic、epoch、版本摘要"] --> O["節點 SQLite 保存自己的票與 outbox"]
    O --> R["直接傳送或經中介 · 依 sender、seq 投遞"]
    R --> I["對方 SQLite inbox：去重、緩衝跳號、連續套用"]
    I -->|已投遞| D["送達收據可按原鍵查回"]
    I --> C{"原 holder 能否取得同一摘要的全體票？"}
    C -->|可以| H["register.sqlite 同交易保存證書、把 holder 改為 beta"]
    H --> M["從生效紀錄重建 handoff.md"]
    C -->|分票或缺票| U["保持 alpha，summary 記錄未決"]
```

[使用手冊](USER-GUIDE.md) · [系統設計](SDD.md)
