# Gatling 多代理協作實驗室

Gatling 用可重跑的小型實驗研究多個 AI agent 如何分工、交接與驗收。例如，同一張工單有兩個 worker 競領時，誰能提交結果？建置中斷後，下一個 session 能從哪份收據接手？每輪由人選定問題與通過條件，agent 在固定輸入下執行，將產物、故障與測試結果留給下一位讀者查核。

## 第一次使用

從 Gatling 根目錄用 Python 3 執行以下兩行。第一行重播六個已記錄的協調者事件，使用本機資料即可完成。第二行檢查各輪執行紀錄的格式與引用路徑。

```sh
python3 simulator/bot.py --replay runs/010-bot-simulator/codex.json
python3 tools/check_runs.py
```

重播會逐案顯示協調者如何處理提問或派工要求。要判斷某個方案是否達成產品目標，請從該案的手冊進入，核對預期輸出、實際產物與驗收條件。[模擬器用法](simulator/README.md) · [實驗手冊與資料流圖索引](plans/orchestration-designs/README.md)

## 依問題找入口

| 我想知道 | 從哪裡開始 |
| --- | --- |
| 什麼情況適合共享工單、主管委派、DAG 或其他編排方式？ | [十種編排實驗](plans/orchestration-designs/README.md)按使用情境連到各案的需求、設計、手冊和資料流圖。 |
| 想看一次真正的 agent 開發與接手，有哪些證據？ | 從 [DAG 使用手冊](plans/orchestration-designs/04-dag/USER-GUIDE.md)重跑本機案例，再讀[開發與獨立驗證的既有收據](runs/04-dag-agent-handoff/live.json)，核對兩個 session 使用的提交與測試。 |
| worker 如何從隊列領工作？過期提交怎樣處理？ | [調度實驗紀錄](runs/task-scheduler-lab/README.md)說明已跑過的案例；[編排與 harness 的共用契約](plans/task-scheduler-lab/workflow-harness.md)另列各案後續接線與故障驗收條件。 |
| Grok 如何看看板、產生草稿並確認已回覆？ | [看板助手手冊](plans/grok-board-assistant/USER-GUIDE.md)提供固定試點版本和本機重播命令；[資料流圖](plans/grok-board-assistant/DATA-FLOW.md)可追到批准與回讀。[實機觀察](docs/grok-bot.md)另記平台上的行為。 |
| 我要挑一題，或在新對話接續既有工作 | 新題從[案例目錄](cases/README.md)選。既有工作先讀工作分支上的 `runs/<run-id>/run.json`，找出來源版本、證據與 `next_prompt`。[紀錄格式](runs/README.md) · [協作規則](AGENTS.md) |

## 根目錄導覽

| 目錄 | 內容與用途 |
| --- | --- |
| [cases/](cases/README.md) | 選題用的輸入材料。包含按版本整理的來源目錄、離線規格快照與以合成資料編寫的題本。 |
| [plans/](plans/) | 實驗要問的問題、產品需求和技術設計。早期計畫是單一文件；編排方案各有子目錄，部分實作與測試也放在方案旁。 |
| [runs/](runs/README.md) | 每次實際嘗試的帳本。找某輪的狀態、測試、比較結果、故障紀錄或接手提示時到這裡；部分試點的可執行程式也隨 run 保存。 |
| [deliveries/](deliveries/) | 開發工單實際交回的程式與配套測試，依工單號及工作包識別碼分層。可和對應 run 的交付收據一起查。 |
| [simulator/](simulator/README.md) | 本機協調者、批准與回覆流程的模擬程式及測試。可重播已提交的事件，亦提供需模型登入的互動模式。 |
| [ops/](ops/) | 主機初始化、工作區管理、開發工作包、運維操作台與驗證程式。用來理解 worker 曾如何安裝、執行與交件。 |
| [docs/](docs/) | 跨實驗共用的架構、角色演變、Grok 平台觀察及授權證據說明。[架構與角色](docs/architecture.md) · [批准證據](docs/approval-evidence.md) |
| [prompts/](prompts/) | 可交給新 session 的啟動提示。目前的 [NEXT.md](prompts/NEXT.md) 對應 001 交接演練；其他 run 的專用提示由各自帳本指定。 |
| [tools/](tools/) | 全庫執行紀錄的檢查器與其單元測試。新增或修改帳本後可在本機先驗證。 |
| [.github/](.github/) | [workflows/](.github/workflows/) 保存 GitHub Actions 的里程碑檢查與各實驗專測。要確認某個 PR 實際跑了哪些檢查，可對照 workflow 的觸發路徑與該 PR 的 CI 收據。 |

## 歷史運維實驗

041 記錄了三台實驗主機的 Gatling 入口退場，以及當時對 worker 和收據的核對結果。重建這批試點時，從退場紀錄確認前置條件。模擬器沿用的歷史工單對照可在 [bot.py 的 ROUTES](simulator/bot.py) 查閱。舊的工單命令和安裝範例保存在各輪歷史文件中。[退場與復用紀錄](runs/041-retirement/README.md) · [安裝與登入流程](runs/006-mobile-ops/README.md) · [開發工作包](runs/020-development/README.md) · [操作台](runs/021-console/README.md)
