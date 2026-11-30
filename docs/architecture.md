# Gatling 的派工、執行與主機角色


目前部署狀態：041 已停用 hzv、de-1、hzd 的 Gatling 實驗入口。下列流程圖描述已驗收的設計。見[退場與復用紀錄](../runs/041-retirement/README.md)。

## 從入口追到收據

```mermaid
flowchart TD
  H["Owner 確定問題、規格與驗收"] --> I["GitHub 工單與指定版本"]
  G["Grok 讀 PR 與收據，向 KC 摘要"] -.->|"KC 聊天逐次批准後轉交工單命令"| I
  I --> T["三台 VPS 的標籤與固定工單對帳"]
  T -->|"status／verify"| V["本機狀態或固定 verifier"]
  T -->|"preflight hzv"| PF["在原工單列出規格、來源 SHA、驗收案例數及批准指令"]
  PF --> H2["Owner 核對後新增 develop hzv DIGEST 留言"]
  H2 --> T
  T -->|"核對批准身分、主機與工作包摘要"| P["hzv 的本機開發隊列"]
  T -->|"批准時摘要已變"| B["原工單回覆 BLOCKED 與更正方式"]
  P --> C["全新 Codex 生成兩份 Python 檔"]
  C --> A["隔離測試與固定版本的驗收程式"]
  A --> R["推送分支、核對 head、回收工作區、Draft PR"]
  R --> I
  V --> I
  L["預先入列的 019 唯讀接手"] --> M["GitHub 信箱與 hzv SQLite 仲裁"]
  M <--> S["de-1 接手，檢查服務狀態"]
  M --> I
  O["值班 CLI"] --> E["依命令 ID、工作摘要或租約查證狀態"]
  E --> F["唯一外部證據一致時補登"]
```

| 想做的事 | 入口與執行主機 | 已驗收的結果 |
| --- | --- | --- |
| 從手機查主機、驗證服務 | 新開 owner 工單並加 gatling:HOST 標籤，或進原主機頻道；留言 status HOST 或 verify HOST | 三台 VPS 各自回來源工單。[018](../runs/018-rollout/README.md) |
| 中控離線後讓另一台 VPS 接手 | 在兩台預先准入同一工作單。hzv 管仲裁，de-1 取得新世代後執行唯讀檢查 | 首代程序退出後完成接手，工單與權威端均有終態。[019](../runs/019-offline/README.md) |
| 在手機預檢工作包 | 在有唯一主機標籤的 owner 工單留言 `preflight hzv` | 同單取得固定來源與批准指令。修正後以新留言重查。[027](../runs/027-mobile-preflight/README.md) |
| 從規格交付 Python 函式 | 在 hzv 工單填工作包，以 develop hzv DIGEST 留言核定 | 新 Codex 實作、測試、開 Draft PR；中控另依 owner 授權合併。[028 無人值守交付與接手](../runs/028-unattended/README.md) |
| 定位卡點、補登遺失的本機證據 | 在持有狀態的 VPS 執行 ops/console.py，指定 mobile、lease 或 development | 可從真實工作追到收據；缺少的本機 sent 指標可依唯一遠端收據補登。[021](../runs/021-console/README.md) |

## 設計與值班原則

| 設計決定 | 為什麼 | 哪裡核對 |
| --- | --- | --- |
| 人核定問題、規格和驗收；程式處理識別、路由、狀態與收據；LLM 解決實作問題 | 接手者能重算驗收結果，推理成本集中在需要判斷的步驟 | 來源工單、核定留言、完整 SHA 與測試 |
| 讓工作資料描述差異，讓執行器決定可執行操作 | 限定版本、工種與參數後，工作包可驗證、可重跑，無需把 shell 或完整對話嵌入設定 | 工作包欄位、schema、允許的 repo 及操作 |
| 用穩定工作 ID 串起來源與收據；用 attempt、owner 和世代區分執行 | 同一事件重送可去重；過期 worker 的寫入須由結果儲存端判定 | 本地工作目錄、仲裁資料與 GitHub 留言 ID |
| 每個外部效果先能查，再決定是否重試或補登 | 寫入成功而回應遺失時，重跑可能產生第二張 PR 或收據 | 預期 repo、來源工單、分支、完整 head 及唯一留言 |
| 只把操作步驟、版本與驗收證據納入 Git | 新 session 只需工單與固定版本；臨時工作區和排障資料有各自的位置 | run.json、README、next.md、主機狀態目錄 |

值班時先辨認所用工種及其權威狀態位置，再沿來源、入列、claim、執行、外部效果、收據順序查證。只有已驗證的唯一外部效果可以補登。遇到衝突或必要的人類決定時，留下待決事項，交回 owner。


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

## Grok 的事件與派工

依 Grok 側在 #55 更新的設計，PR 事件可喚醒背景 routine，Issue 留言則由 Grok 所在電腦約每五分鐘輪詢，休眠會延後處理。這和 VPS 的工單對帳是兩個獨立的程序。公開回覆還需通過審查卡；未看到留言時，內部喚醒與卡片狀態皆待查。派工需要 KC 在 Grok 聊天中對該次操作明確核准。Gatling 工單主機和模擬器各自的權限規則仍按其實作運作。[Grok 側設計](grok-bot.md) · [公開回執驗收](../runs/023-grok/README.md)

```mermaid
flowchart LR
  PR["PR 事件"] --> G["Grok routine 讀 main 規則並稽核"]
  I["Issue 留言"] --> P["Grok 電腦定時輪詢"] --> G
  G --> C["公開回覆審查卡"] --> A["符合格式的公開回執"]
  K["KC 在 Grok 聊天中核准該次操作"] --> D["Grok 提交該次派工"]
  D --> V["VPS 既有工單入口"] --> R["主機收據"]
```

## 接收任務的 Codex 如何取得核准訊息規則

開發、驗證、交接及本機協調者模擬器在啟動 Codex 前，由 ops/receiver_prompt.py 從**已部署 checkout** 的根 AGENTS.md 讀取標記段落並加入該次任務。暫存目錄、歷史 source SHA 與 worker 輸出格式均可繼續獨立使用。規則適用於擬給 owner 的核准或轉交文字；核准權仍由既有工單與執行器驗證。規則變更隨 runtime 版本部署，更新 main 後需更新常駐 worker 才會生效。

## 關閉中控對話後

此對話目前兼任里程碑協調與值班操作台。已核定的 hzv Python 開發包由常駐入口喚起全新 Codex，可獨立交付 Draft PR。跨機離線接手目前只驗證預准入的唯讀工作。模糊需求拆解、選下一個里程碑、例外處置及依授權合併仍由協調者承接。可逐步把「讀取就緒工作、在固定版本核對 CI、保存交接與待決原因」放入可重啟的程序，並按需喚起規劃 agent。Grok 繼續向 KC 呈現結果。這段描述以歷次里程碑的驗收為準。
