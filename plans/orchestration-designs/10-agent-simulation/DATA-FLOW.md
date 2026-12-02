# 十代理模擬資料流

回合以凍結的輸入與回應推進。能否重現由提交過的事件序列及其摘要判定。

```mermaid
flowchart TD
    S["seed、角色策略、訂單與期初庫存"] --> V["引擎產生各席位的回合視圖"]
    V --> F["依版本、視圖及提示摘要查 responses.cache"]
    F -->|命中| E["依席位和行動序號裁定成交或拒絕"]
    F -->|缺項| STOP["回報缺項鍵，停止該輪"]
    E --> TX[("outbox.sqlite，以 tick 為單位提交")]
    E -->|下一回合| V
    TX --> LOG["events.jsonl 事件與 sources.jsonl 決策來源"]
    LOG --> COMP["逐組統計履約數、比對事件摘要與第一個差異"]
    COMP --> R["comparison.json"]
```

[使用手冊](USER-GUIDE.md) · [系統設計](SDD.md)
