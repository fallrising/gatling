# 多案盲評資料流

私有提案、匿名裁決輸入與身份對照表由不同路徑保存。輸出報告記錄硬性相容檢查及移植結果。

```mermaid
flowchart TD
    I["spec.md 與三份 fixture"] --> G["複製相同規格到每個私有提案目錄"]
    G --> RAW["ctx/P*/ 的原始提案"]
    RAW --> A["匿名器篩選欄位並依 seed 洗牌"]
    A --> MAP["mapping.json 私有案號對照"]
    A --> ANON["adjudication/input 匿名候選"]
    ANON --> S["single 單評"]
    ANON --> C["cross 雙評與移植重驗"]
    S --> OUT["outbox/report.json 比較結果"]
    C --> OUT
    C --> LOG["cross/report.md 與 review-log.jsonl"]
```

[使用手冊](USER-GUIDE.md) · [系統設計](SDD.md)
