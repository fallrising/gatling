# Gatling 的派工、執行與主機角色

## 018 後實際運行方式

```mermaid
flowchart TD
  H["Owner／具相同 GitHub 身分的 bot"] --> C["固定運維頻道：hzv #17、de-1 #20、hzd #22"]
  H --> D["Owner 新開工單，標記 gatling:HOST"]
  C --> M["各 VPS 的 mobile timer，約每分鐘讀取"]
  D --> M
  M --> G["比對作者、完整指令與主機"]
  G -->|status| S["讀本機服務狀態"]
  G -->|verify| Q["005 本機持久隊列"]
  Q --> W["systemd.path 啟動唯讀 Codex 驗證"]
  W --> R["本機收據與 outbox"]
  S --> R
  R --> I["回來源工單；舊無來源收據回固定頻道"]
  K["中控經 SSH 派送 015 固定交接"] --> P["hzv 的 015 隊列與新 Codex"]
  P --> F["實驗工單 #35"]
```

| 項目 | 實際取值和來源 | 改動方式與範圍 |
| --- | --- | --- |
| 允許的 repo 與作者 | mobile.py 固定 fallrising/gatling 和 fallrising | 目前是權限邊界。新增 repo 需要授權、測試及部署 |
| 固定主機頻道 | init-vps 安裝時傳入 host、issue，由 systemd 保存 | 三台皆可繼續使用；固定頻道亦接收既有無來源收據 |
| 一次性工作工單 | 各主機列出同 repo、owner 建立、open、未鎖的 issue，以精確標籤 gatling:HOST 選取；排除 PR | 直接開新工單加標籤，在留言寫完整指令即可；hzv、de-1、hzd 均已驗收 |
| 去重與回覆目的地 | GitHub 留言 ID 是工作識別；hzv 入列前持久保存來源工單 | 關閉或移除標籤後停止接新指令；已接收工作仍向原工單對帳。重新加標籤會檢查仍存在的未處理留言 |
| 已開放的工種 | status 查服務；verify 執行 005 固定 verifier 與 SHA | 更換工作工單無須部署；新增工種仍需定義驗收與授權 |
| 015 的 #35、run 路徑及 SHA | 歷史交接實驗的固定輸入 | 獨立的 SSH 派工入口。泛用開發任務仍需要獨立工作包 |
| Grok 的事件訂閱 | 由 Grok 端管理 | Gatling 尚未取得其實際 repo／事件清單 |

## 跨機租約實驗

```mermaid
flowchart LR
  A["de-1 worker"] <--> M["017 中控：短期 SSH 轉送"]
  B["hzv worker"] <--> M
  M <--> L["hzv SQLite 仲裁：owner、世代、到期時間"]
  L --> R["效果、收據、可重建的時間線"]
```

兩個 worker 在不同主機競爭；017 中控需在線轉送。這條實驗路徑尚待接入常駐隊列。中控也可以另經 SSH 安裝、更新及排障。[跨機驗收](../runs/017-cross-host/steps.md)

## 中控離線的跨機接手

```mermaid
flowchart LR
  H["中控預先准入動態 issue，排程後離線"] --> I["GitHub 工單與固定格式訊息"]
  A["hzv user timer：首代 claim 後退出，再啟動仲裁"] <--> I
  B["de-1 user timer：申請接手、讀本機服務狀態"] <--> I
  A --> D["hzv SQLite：世代核對、效果與唯一收據"]
  D --> A
```

019 的兩個 timer 已部署在固定 SHA 的 checkout，安裝紀錄為 `~/.local/share/gatling/offline-019.tsv`。兩機各自維護本機已准入的工單，並按工單回讀結果。兩機共有同一 GitHub owner 身分；本輪限定的工種為唯讀服務狀態。hzv 是單一仲裁端。[離線驗收](../runs/019-offline/README.md)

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


## 值班操作台

| 要查的問題 | 讀取的證據 | 補償入口 |
| --- | --- | --- |
| mobile 命令卡在哪一段 | 工單原留言、來源綁定、入列與執行時間、outbox、sent、GitHub 回貼全文 | `ops/console.py mobile HOST COMMENT_ID --repair-sent`，在同一工單鎖內採用已存在的唯一完整收據 |
| 哪台曾持有租約 | `ops/console.py lease DATABASE JOB`，一次 SQLite 快照讀取 claim、到期、世代、效果與收據 | 重播或接手採既有仲裁流程 |
| 開發工作包有沒有交付 | `ops/console.py development DIGEST`，讀取已驗證套件、worker 結案與工作區收據 | `ops/package.py reconcile DIGEST` 依已保存交付 head 及遠端 PR 完成後段對帳 |

CLI 在保存該筆狀態的主機執行，hzv 的本輪 checkout 是 `~/.local/share/gatling/021`。工作包的結果與獨立補登分列保存，方便追查先前的 BLOCKED。[021 實驗與重播](../runs/021-console/README.md)
