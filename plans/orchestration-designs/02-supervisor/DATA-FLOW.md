# 有界主管委派資料流

沿任務樹查父節點的可用預算，再依工作、候選版次與審查收據判定是否結案。

```mermaid
flowchart TD
    INPUT["三個子題、總預算與驗收規則"] --> S["主管建立任務與指派"]
    S --> DB[("state.sqlite 任務樹與預算")]
    DB --> W["指定 worker 產生版本化候選"]
    W -->|"提交並扣除步數"| DB
    DB --> R["reviewer 讀取固定版本並依 rubric 判斷"]
    R -->|"fail，產生新版本"| W
    R -->|"pass 收據"| S
    S -->|"核對當前版本並關閉"| DB
    DB --> E["匯出任務樹、worker_outbox 與 review_queue"]
```

[使用手冊](USER-GUIDE.md) · [系統設計](SDD.md)
