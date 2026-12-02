# 跨 CLI 接手資料流

用同一份交接包比較兩個第二步執行器。流程是否停線可從主管終態與每步原始輸出回查。

```mermaid
flowchart TD
    T["task.json · 原名與新名"] --> P["主管探測版本後啟動 planner"]
    P --> N["正規化 stdout、stderr、exit"]
    N -->|有效計畫| H["handoff.json 與摘要指向 plan.json、counter.py"]
    H --> S{"查回必要效果，選第二步"}
    S -->|baseline| A["新程序 planner apply"]
    S -->|trial| B["新程序 refactor --handoff"]
    A --> O["驗證接手包與檔案摘要，寫 apply/counter.py"]
    B --> O
    N -->|退出或解析錯誤| E["blocked · supervisor_state.json"]
    S -->|效果未知| E
    N --> L["run_log.ndjson"]
    O --> L
```

[使用手冊](USER-GUIDE.md) · [系統設計](SDD.md)
