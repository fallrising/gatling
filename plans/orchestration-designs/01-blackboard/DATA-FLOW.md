# 共享工單資料流

工單資料庫決定目前候選與持有者。交接者應一併查看待辦、未決問題及獨立的接受紀錄。

```mermaid
flowchart TD
    F["兩個合成 Git repo 與版本情境"] --> W["Worker 認領工單、提交候選與交接"]
    W -->|"工單、規格版本、世代、租約"| DB[("SQLite 黑板")]
    R["複查者確認指定候選"] --> DB
    DB --> BASE["baseline 兩份工作紀錄與候選檔"]
    DB --> BOARD["shared/REQ-A 工單與候選檔"]
    BASE --> M1["第一個 mock 接手程序"]
    BOARD --> M2["第二個 mock 接手程序"]
    M1 --> G["主持程式核對預存答案"]
    M2 --> G
    G --> OUT["report.json 逐欄結果與計時"]
```

[使用手冊](USER-GUIDE.md) · [系統設計](SDD.md)
