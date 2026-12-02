# Swarm 規劃與整合資料流

葉任務留下候選，整合者核對路徑與全局結果後才記錄提交。預算不足時報告仍須保留未完成清單。

```mermaid
flowchart TD
    J["tasks.jsonl · 任務、repo、deps"] --> P["planner 產生 schedule.json：順序、路徑、基底摘要"]
    P --> W["依賴就緒、路徑可用且額度足夠才分配工位"]
    W --> C["candidates/task-id/patch.json · 每個葉任務各一份"]
    W --> B["pool.json：已完成、失敗、預算、每 tick 活動工位"]
    P --> I["單一整合者：取得檔案鎖，核對舊意圖與回執"]
    C --> I
    B --> I
    I --> F{"組裝基底並檢查跨任務相容性"}
    F -->|通過| O["outbox 與 results 回執按 submit_id 核對"]
    F -->|衝突| X["保留候選與衝突路徑"]
    O --> R["results/integration-report.json"]
    X --> R
```

[使用手冊](USER-GUIDE.md) · [系統設計](SDD.md)
