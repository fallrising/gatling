# Actor 房間資料流

每個 actor 按序讀下一封信。來源狀態、游標及送給目的 actor 的信件同交易提交。

```mermaid
flowchart TD
    S["發送者傳入角色、訊息 ID 與內容"] --> E["Room.send 依角色與訊息 ID 去重"]
    E --> M[("SQLite mail，按角色編號")]
    M --> T["Room.turn 讀取 last_seq 加一的訊息"]
    T --> H["固定 handler 讀自身狀態，產生新值與待寄信"]
    H --> TX["單筆交易更新來源游標、值、回覆及目的信箱"]
    TX --> M
    TX --> C[("SQLite state，供重開或卸載後恢復")]
    C --> T
    C --> A["owner 指定已提交的角色與游標"]
    A --> AC[("acceptance")]
```

[使用手冊](USER-GUIDE.md) · [系統設計](SDD.md)
