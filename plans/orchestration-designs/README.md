# 十種多代理協作設計

這一輪交付十個可各自評估的設計，每案各有一份產品需求（PRD）和技術設計（SDD）。讀者是一位管理多個工程 repo 的 owner，以及隔天接手的工程師。共同目標是讓讀者能決定是否值得試驗，並能從文件設計一個可以失敗的小型對照。本文檔里程碑僅提議實驗；產品驗收、啟動新 run、部署及外部服務寫入另外決定。

驗收文件時，逐案檢查使用者問題、適用條件、可觀察結果、代價、系統邊界、資料契約、失敗處理及對應測試。固定比較案例、基準、資源上限及停止條件，將已完成的歷史證據與預期結果分開。工作進度見[本輪紀錄](../../runs/orchestration-designs/run.json)。

## 從工作問題選方案

| 設計 | 何時值得試 | 需求、設計與實作文件 |
| --- | --- | --- |
| 01 共享工單 | 換人時要重新解釋進度，或兩人可能同時接手 | [PRD](01-blackboard/PRD.md) · [SDD](01-blackboard/SDD.md) · [手冊](01-blackboard/USER-GUIDE.md) · [資料流](01-blackboard/DATA-FLOW.md) |
| 02 單主導、有界委派 | 一項需求有可獨立驗證的子題 | [PRD](02-supervisor/PRD.md) · [SDD](02-supervisor/SDD.md) · [手冊](02-supervisor/USER-GUIDE.md) · [資料流](02-supervisor/DATA-FLOW.md) |
| 03 同題多案 | 設計一旦選錯會造成大面積返工 | [PRD](03-ensemble/PRD.md) · [SDD](03-ensemble/SDD.md) · [手冊](03-ensemble/USER-GUIDE.md) · [資料流](03-ensemble/DATA-FLOW.md) |
| 04 有界 DAG | 已知的工序要等依賴、隔日要續跑 | [PRD](04-dag/PRD.md) · [SDD](04-dag/SDD.md) · [手冊](04-dag/USER-GUIDE.md) · [資料流](04-dag/DATA-FLOW.md) |
| 05 跨 CLI 主管 | 想保留既有工具並替換執行者 | [PRD](05-cross-cli/PRD.md) · [SDD](05-cross-cli/SDD.md) · [手冊](05-cross-cli/USER-GUIDE.md) · [資料流](05-cross-cli/DATA-FLOW.md) |
| 06 同儕交接 | 兩個工作會話需要直接協商介面或轉移責任 | [PRD](06-peer-handoff/PRD.md) · [SDD](06-peer-handoff/SDD.md) · [手冊](06-peer-handoff/USER-GUIDE.md) · [資料流](06-peer-handoff/DATA-FLOW.md) |
| 07 持久工單與事件喚醒 | 程序會退出，工作還在等待外部條件 | [PRD](07-durable-wakeup/PRD.md) · [SDD](07-durable-wakeup/SDD.md) · [手冊](07-durable-wakeup/USER-GUIDE.md) · [資料流](07-durable-wakeup/DATA-FLOW.md) |
| 08 多層規劃與 worker 群 | 跨模組的大批次修改已有可重跑的全局檢查 | [PRD](08-swarm/PRD.md) · [SDD](08-swarm/SDD.md) · [手冊](08-swarm/USER-GUIDE.md) · [資料流](08-swarm/DATA-FLOW.md) |
| 09 Actor 房間 | 多個角色在同一個可休眠的會話中協作 | [PRD](09-actor-room/PRD.md) · [SDD](09-actor-room/SDD.md) · [手冊](09-actor-room/USER-GUIDE.md) · [資料流](09-actor-room/DATA-FLOW.md) |
| 10 群體模擬 | 想分辨分工來自行動策略、制度或偶然 | [PRD](10-agent-simulation/PRD.md) · [SDD](10-agent-simulation/SDD.md) · [手冊](10-agent-simulation/USER-GUIDE.md) · [資料流](10-agent-simulation/DATA-FLOW.md) |

工單決定到哪裡找權威紀錄，主管決定誰拆工，DAG 決定何時可跑，P2P 決定誰能直接聯絡誰。產品中可組合，實驗先一次只切換一個機制。群體模擬的單位是回合與履約，不與工程方案的 PR 吞吐量排名。

手冊內的命令可從 Gatling 根目錄執行；每案的資料流圖描述該實作，手冊末段另列 Opus 5.5 與 agy Neon 的逐案審查、故障條件及判讀依據。共用隊列接線的驗收條件見[整合契約](../task-scheduler-lab/workflow-harness.md)。

看板助手的試點可從[使用手冊](../grok-board-assistant/USER-GUIDE.md)和[資料流圖](../grok-board-assistant/DATA-FLOW.md)進入。

## 讀取實驗結果

比較兩組時固定案例、版本、工具、故障時點、可用時間及預算。優先記首次通過件數／全部件數、就緒至獨立接受的時間、人工補述次數與重工。模型與運算的全部投入（含失敗、重試及驗證）除以被接受件數，人工分鐘另列。零件通過時列原始投入；計費缺報填未知。各案的數字是候選試點參數，離線替身只能驗證協定。若要判斷模型品質或實際費用，需另行決定真實試驗與預算。

## Gatling 已有的證據

- [002 接手計畫](../002-pr-recovery.md)固定來源與候選 PR，提供冷啟動查回的對照方法。
- [016 租約](../../runs/016-lease/README.md)把過期執行者拒擋在受仲裁的寫入點。若要對外部系統作同等保證，需再驗該系統的寫入路徑。
- [028 無人值守工作包](../../runs/028-unattended/README.md)與 [039 送審](../../runs/039-review-gate/README.md)分別提供特定交付與回應遺失的案例。[041 退場紀錄](../../runs/041-retirement/README.md)保存主機停用狀態。本輪試點設計使用本機替身，不依賴這些主機。
