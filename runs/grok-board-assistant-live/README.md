# 一張真實 PR 的 Grok 看板問答

KC 指定 #129 作為實機測試位置。原串已發出一則點名，識別碼為 `gatling-board-129-ac2-01`。這張 PR 提供固定候選版本與可重跑的離線 AC2 專測。公開提問請 Grok 查證結果，將確切答覆交 KC 在 Grok 內核准一次，再貼回同一串。[原始點名](https://github.com/fallrising/gatling/pull/129#issuecomment-7372309184) · [候選版本專測收據](ac2-receipt.json)

## 讀取目前結果

在 Gatling 根目錄執行以下命令，需要可讀取此 repo 的 GitHub CLI。程式從 GitHub 取回固定提交的條款與六項具名測試結果，讀取原討論串的所有留言頁，最後核對 PR 的當前 head。原請求的數字鍵、更新時間與正文 SHA-256 存於 [request.json](request.json)。原文副本只供核對。[已保存的實機觀測](observation.json)

```sh
python3 -B ops/board_live.py runs/grok-board-assistant-live/request.json
```

| 狀態 | 判讀 |
| --- | --- |
| `awaiting_public_reply` | 公開串尚未出現可關聯的答覆。保留原鍵繼續回讀。 |
| `awaiting_owner_receipt` | 看得到一則引用正確來源的協調回覆，仍需查核 KC 核准的文字與範圍。 |
| `needs_recheck` | 來源或 head 改變、回覆不唯一、只有收件確認、欄位不全，或私聊收據與公開結果不符。 |
| `confirmed` | 目前原串恰一則符合條件，目的地、head、問題版本與核准正文都符合 KC 的確認。 |

結案退出碼為 0，待核對或等待回覆為 2，API 或資料讀取錯誤為 1。各次查驗只會讀取 GitHub。公開留言和帳號無法證明平台曾建立幾張待批或過期卡片，該數字持續標示 unknown。

## KC 看見批准卡時

在 Grok 私聊先看目的地、完整 SHA、SDD 與具名收據。草稿須交代六項測試驗證的是指定版本的離線 AC2。KC 若同意這段對外文字，可在原卡核准，並保留顯示的公開正文以供比對。卡片未出現或逾期時，請回報看見的狀態，沿用同一公開點名。

核准後，可從 KC 的紀錄建立私人的本機 JSON。以下欄位取自 KC 實際核准的卡片，`approved_body_sha256` 對確切公開正文的 UTF-8 bytes 計算，保留原有換行。將檔案放在工作樹外，用 `--owner-receipt /path/to/private.json` 加入回讀指令。程式輸出證據種類與公開留言連結；私聊內容留在 KC 手上。

| 欄位 | 值 |
| --- | --- |
| `origin`, `destination` | 這則點名的完整 permalink、核准貼回的 PR 網址 |
| `head`, `trigger_sha256` | 批准對應的候選 SHA 與 [request.json](request.json) 中的問題版本摘要 |
| `approved_body_sha256` | KC 審閱文字的摘要 |
| `cards_approved`, `ac2_scope_reviewed` | KC 實際核准的張數，以及是否確認草稿正確說明離線 AC2 證據範圍 |
