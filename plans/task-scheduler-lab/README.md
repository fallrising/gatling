# 任務調度實驗室｜設計草案，尚未認領 run

## 問題與邊界
使用者與助手整理需求；Grok 追蹤看板、答覆低風險請求或帶回選項。Issue 或提案 PR 是來源，不是執行授權。入口核對 repo、批准者、固定 revision、規格摘要和可執行範圍，重送無新工作；變更摘要須重新批准。GitHub 顯示決策、進度摘要、交付連結，不承載心跳或租約。

首輪只驗證：兩個獨立行程爭同一工作，持有人失聯後能恢復，且只有一份有效終態。不測真模型、不花 API 額度、不寫 GitHub。Java 21 調度器擁有本機 SQLite；兩個 worker 經 loopback API，每個 worker 跑可暫停的假 agent。GitHub 與交付服務先用可持久化替身。此選型為了容易注入故障，不預設 Java 比 Python 快。

## 資料契約
- `task`：id、source、spec_digest、type、payload_ref、state、attempt、generation、holder、lease_until、available_at、last_error。授權與驗收規格固定，不接受隊列內的任意 shell 字串。入口事件 ID 唯一；另對 (來源, 批准的摘要, 工作種類) 設唯一鍵，兩則批准也不能重建同一工作。
- `exchange` 是路由規則而非一個儲存隊列。首輪一條固定規則將已批准工作導向 `development`；不認得的工種拒收並回報。ready、延遲重試、dead 是同一資料表的不同可查集合，索引 (type,state,available_at)，不先引入 broker 或多份真相。
- `effect`：跨 attempt 不變的 effect_key、預期輸出及摘要、狀態、外部收據。`outbox` 保存待傳送的效果意圖，`history` 保存來源、每次狀態轉移與原因。密鑰只放執行環境，不入任務、收據或 GitHub。

## 領取與失效
不設全域應用鎖；不是宣稱 SQLite 無鎖。`claim(type,worker)` 在短交易內挑一個到期可跑任務，依原 state/generation 條件更新並回傳新世代、隨機 lease token 與到期點；交易成功才算領到。generation 只增不減。lease 預設 30 秒，每 10 秒續租（實驗參數）。時計由調度服務權威端提供。renew、release、fail、complete 都要符合 task、holder、token、generation、running 且尚未到期；零列更新回 stale，不得改動任何狀態。SQLite busy 做短退避，不消耗工作 attempt。

正常路徑 ready → running → publishing → succeeded。complete 只提交驗收結果與 outbox 意圖，兩者同交易；worker 不直接開 PR。發布者依穩定 effect_key 發送、回讀後結案。GitHub 沒有通用 exactly-once 保證：唯一符合的來源／分支／head／可信作者收據才補登；不明先對帳，矛盾隔離，不因一次查無結果就盲送。承諾的是可拒絕舊結果，不是保證外部模型絕不重算或重複計費。

running 遇暫時錯誤或租約逾時 → retry_wait → ready；每次成功領取才加 attempt，首輪最多三次，失敗後延遲 1、2 秒加 jitter。不可重試的輸入錯誤或用盡次數 → dead，保留原資料。授權者重送死信須留下原因、建立關聯的新執行記錄、先查既有效果；規格改變另行批准。publishing 超時走效果對帳，不回頭重新跑 agent。

## 故障驗收（開發後填證據，不是已通過）
|注入點|必須可觀察到|
|---|---|
|相同事件、不同留言同摘要；兩行程同時 claim|一個 task，一個當期 holder|
|A 暫停，逾期，B 接手；A 恢復|新世代大於舊世代；A 的 renew/release/fail/complete 均無效，B 不受影響|
|在 complete 交易前後 kill；重啟 scheduler|不存在已交付但缺 outbox 意圖的半筆記錄；只有一份有效終態|
|發布成功後丟回應；替身暫時不可讀或回傳衝突|唯一證據恢復後補登、不重跑；矛盾隔離；保留原始失敗|
|連續失敗、SQLite busy、worker 時鐘偏移|重試不早到；第三次失敗進 dead；busy 不燒完配額；worker 時鐘不能提前搶回任務|

每案保留 task_id、時間線、generation、attempt、效果筆數及替身呼叫次數。量測 claim 延遲及 busy 比例，與 agent 執行時間分列。沿用 Gatling 017/019 的世代驗收、028 的交付證據及 031 的補登原則。

## 擴展順序與停止點
1. 先做單機持久化閉環，以上故障矩陣通過才接真服務。
2. 僅把 worker 搬到第二台 VPS，透過 Tailscale 呼叫同一權威 API；不可跨主機共享 WAL 檔。以主機身分限制工種、repo 及可寫操作；測斷網、過期、重連。權威端離線時停止新領取，不選第二個 SQLite 主庫。多調度器或備份還原另開實驗，還原不得讓舊世代憑證復活。
3. 分開接 GitHub adapter、pi/Codex agent、LLM API gateway。先查 active repo 的授權與實際介面；gateway 提供推理，不負責執行工具。訂閱轉接與隊列元件均未認定相容。
4. 最後驗 parent/child：以 (parent, step_key) 去重，父工作 waiting_children 時釋放名額；禁止循環，限制深度、子任務數與成本，不繼承超過原批准的權限。子任務完成喚醒父任務，不占用 worker 空等。

## 獨立評審
Claude Code `claude-opus-5-5` 對設計概要的唯讀評審指出：世代不能保護未受控的外部效果；單機 SQLite 也不能證明多 VPS 安全。上方已將兩點轉成故障驗收及擴展門檻。未將此評審視為實測。

下一次任務：owner 核對上述首輪問題與驗收後，按 AGENTS.md 建立正式 run，只實作單機假服務閉環並回報故障注入證據；不部署、不連真模型、不合併。
