# Gatling 的派工、執行與主機角色

## 已部署的流程

```mermaid
flowchart TD
  owner["Owner：問題、規格、授權、驗收"] -->|手機固定操作| issue["每台主機一張 GitHub Issue"]
  owner -->|需求與判斷| grok["Grok Bot：理解需求、整理決策"]
  pr["GitHub PR 留言事件"] -->|喚醒| grok
  grok -->|依明確要求提交操作| issue
  issue -->|每台約每分鐘讀自己的 Issue| gate["主機程序：核對作者、全文、主機名、留言 ID"]
  gate -->|status| status["讀本機隊列服務狀態"]
  gate -->|verify| queue["持久隊列：工作包與認領"]
  queue -->|systemd.path 喚醒| worker["本機 worker"]
  worker --> codex["短生命週期 Codex：執行工作包"]
  codex --> verify["worker 獨立核對 SHA、測試與退出碼"]
  verify --> receipt["本機收據"]
  receipt --> out["outbox：依派工 ID 對帳與補送"]
  status --> out
  out -->|結果與連結| issue
  issue -->|手機查看| owner
  issue -.->|Bot 自述按小時巡查| grok
```

以 GitHub 工單作為人可讀的派工與收件位置。主機保留本地工作與收據。中控另經已授權 SSH 做安裝與維修，此路徑可以接觸服務帳號的其他資源。Cloudflare Access 瀏覽器 SSH 尚待部署。開發任務可採用 007 的專屬 worktree launcher；手機固定驗證仍使用既有唯讀 verifier。[手機操作實作](../ops/mobile.py) · [隊列](../runs/005-queue-01/dispatch.py) · [工作區收尾](../runs/007-workspace/README.md)

## 協調者、主機與執行者

```mermaid
flowchart LR
  human["Owner"] --> control["中控 Codex：部署與核對"]
  human --> bot["Grok：派送已核定的固定操作"]
  control -->|SSH 維護| h1["hzv"]
  control -->|SSH 維護| h2["de-1"]
  control -->|SSH 維護| h3["hzd"]
  bot --> route["依主機 ID 選 GitHub Issue"]
  route -->|#17| h1
  route -->|#20| h2
  route -->|#22| h3
  h1 --> w1["本機 Codex worker"]
  h2 --> w2["本機 Codex worker"]
  h3 --> w3["本機 Codex worker"]
```

主機 ID 代表部署位置。一個協調者可選一台或多台主機；每一筆現行派工只有一台目標。跨機任務要分別留下派工 ID 與收據。圖中的三條路由是可用入口；Grok 在每台主機的逐一派工仍可分別量測。CLI 安裝、協調者可路由、執行已驗收，是三種不同的紀錄。

## 哪些交給程式，哪些交給 agent

| 工作 | 執行方式 | 完成證據 |
| --- | --- | --- |
| 選定工單後辨識固定操作、認領、防重送、回報 | 確定性程式 | 對應同一留言 ID 的工作包及收據 |
| 核對版本、測試與工作區回收條件 | Git、測試程序與 launcher | 退出碼、SHA、保留或回收原因 |
| 釐清模糊需求、提出方案、解釋異常 | 按需啟動 agent | 附依據的建議或待決問題 |
| 擴大權限、改變驗收、核准部署 | owner 決定並記錄範圍 | 可追溯的核定與交付 |

## 角色變更如何記錄

[角色變更紀錄](role-events.json) 按時間追加「加入、變更、停用」事件，每筆載明主機、角色、操作者、允許動作及證據。部署、遷移或撤回角色時，在該里程碑 PR 一起更新事件與受影響的圖。歷史保留，最新有效事件描述該角色的狀態。紀錄供查核，實際權限仍由帳號、主機及已部署程式決定。

## 操作邊界

- SSH 別名屬於發起連線那台裝置的設定。新裝置用已驗證的 tailnet 名稱或 IP，核對 SSH 主機金鑰。操作文件與角色紀錄使用邏輯主機 ID；實際端點與憑證留在受管理的主機設定。
- Linger 讓服務帳號的 user manager 可隨開機啟動、登出後繼續執行。作用範圍包含該帳號的其他已啟用 user units；須盤點既有服務及 agent 用量。
- 現有工單根據 GitHub 作者辨識來源。能以 owner 身分發文的 Bot 同樣能派送已開放操作。加入重啟、部署或跨主機寫入前，需驗證能區分本人核定與 Bot 轉交，並按主機限制執行權限。
