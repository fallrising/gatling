# 有界 DAG資料流

SQLite 記錄節點與 attempt，結果檔保存這一次執行的收據。重啟時先對帳才放行後繼。

```mermaid
flowchart TD
    GRAPH["diamond.json 節點、依賴與假命令"] --> BUILD["建圖、拓撲排序及版本摘要"]
    BUILD --> DB[("demo/state.sqlite 節點狀態與 attempt")]
    DB --> CLAIM["交易核對前驅與兩個執行名額"]
    CLAIM -->|"已就緒"| EXEC["假 CLI 子程序"]
    CLAIM -->|"前驅失敗"| SKIP["後繼標 skipped"]
    SKIP --> DB
    EXEC --> FILE["按節點及 attempt 寫入啟動與結果收據"]
    FILE --> REC["執行結束或重啟時核對收據"]
    REC --> DB
    DB --> STATUS["status 顯示終態與人工待確認項"]
```

[使用手冊](USER-GUIDE.md) · [系統設計](SDD.md)
