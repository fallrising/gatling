# gatling

fallrising 的多 agent 協作實驗庫。人決定問題、規格、驗收條件與框架方向，agent 負責實作、測試及交接。

[架構圖與角色變更紀錄](docs/architecture.md) · [本機協調者模擬器](simulator/README.md) · [真實 Grok Bot 行為](docs/grok-bot.md)（Grok Bot 側更新）

[十種多代理協作方案的 PRD 與 SDD](plans/orchestration-designs/README.md)整理各案的用途、成本、設計契約和可重現的試驗條件。

[Grok 看板助手 PRD](plans/grok-board-assistant/PRD.md) · [單機多程序試驗 SDD](plans/grok-board-assistant/SDD.md)：巡覽十個 session、依據當前 PR 與 CI 回答原串提問、彙整待決事項。

## 手機與 Bot 運維入口

| 主機 | 固定運維頻道 | 查服務 | 跑固定驗證 |
| --- | --- | --- | --- |
| hzv | [#17](https://github.com/fallrising/gatling/issues/17) | `status hzv` | `verify hzv` |
| de-1 | [#20](https://github.com/fallrising/gatling/issues/20) | `status de-1` | `verify de-1` |
| hzd | [#22](https://github.com/fallrising/gatling/issues/22) | `status hzd` | `verify hzd` |

日常工作可在本 repo 新開 owner 工單，加上 `gatling:hzv`、`gatling:de-1` 或 `gatling:hzd`，然後在該工單留下表中的完整指令。固定運維頻道也可沿用。每個新留言 ID 代表一次派工；等候同一工單的對應收據。Bot 在 owner 明確要求時提交，完成後以收據連結回覆。PR 留言可用於喚醒 Grok；真實喚醒、回執與授權見 [真實 Grok Bot 行為](docs/grok-bot.md)（Grok Bot 側更新，2026-11-30）。各主機自行對帳其工單。重啟、部署與 SSH 維修另依授權進行。[服務安裝與登入](runs/006-mobile-ops/README.md)

hzv 的純 Python 開發另用有版本的工作包，核定留言為 `develop hzv <digest>`。值班 CLI 可查詢原始命令、跨機租約或開發摘要。[開發工作包](runs/020-development/README.md) · [操作台](runs/021-console/README.md) · [整體審查](runs/022-review/README.md)

## 從手機開一輪實驗

開一個新的對話，貼上[入口提示](prompts/NEXT.md)原文。接續已開始的實驗時，先讀工作分支上的 `runs/<run-id>/run.json`；一輪交付後，可直接複製紀錄中 `next_prompt` 所指的提示。

| 想知道什麼 | 從哪裡讀 |
| --- | --- |
| 本輪固定什麼、如何驗收 | [實驗 001　乾淨環境交接](plans/001-handoff.md)（含各 run 的分支與盲做規則） |
| 開 PR 後遺失交接網址，能否自行接手 | [實驗 002 計畫](plans/002-pr-recovery.md) · [觀察者啟動提示](runs/002-pr-recovery-01/next.md) |
| 從既有 SDD 選一題 | [案例與選題說明](cases/README.md) · [公開規格目錄](cases/catalog.json) · [18 個私有來源的離線題](cases/curated-private/README.md) |
| 某次嘗試的狀態、證據及下一步 | [執行紀錄格式](runs/README.md) |
| 分工、認領與送審方式 | [協作規則](AGENTS.md) |
| 檢查所有執行紀錄 | 從 repo 根目錄跑 `python3 tools/check_runs.py`（[檢查器](tools/check_runs.py)） |
