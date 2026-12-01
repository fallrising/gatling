# 在本機模擬 Gatling 協調者

需要 Python 3。即時推理使用已登入的 Codex CLI（實測 0.172.0）；離線驗證只需 Python 標準函式庫。從 Gatling 根目錄執行：

```sh
# 用已提交的合成事件與實際 Codex 回答重播，不呼叫模型
python3 simulator/bot.py --replay runs/010-bot-simulator/codex.json

# 以 Codex 即時模擬六個事件，另存新紀錄
python3 simulator/bot.py --record /tmp/gatling-new-record.json

# 對話或單次提問
python3 simulator/bot.py --interactive
python3 simulator/bot.py --say '幫我查 hzd 的服務狀態'
```

互動模式保留最近六輪給模型，輸入 /quit 結束。單次模式的 effect 是預計投遞的工單與全文。例如查 hzd 產生 issue 22 與 status hzd，可直接核對路由。模型只選結構化輸出；模擬器不呼叫 GitHub、worker 或 SSH。即時模式會將輸入傳給配置的 Codex 模型，請用合成資料。執行使用空白臨時目錄、read-only、ephemeral、忽略 user config/rules 並關閉 shell、apps、plugins 與 code-mode host。測試使用 stub provider，真人核定、可信事件來源及 Grok 基礎設施的實際延遲須另外驗證。

## 加入自己的案例

複製 [cases.json](cases.json)，用 --scenario FILE 執行。每筆包含 event（id、source、text）和選填 expect（例如 result 或 effect）。成功退出 0，預期不符退出 1。--record FILE 拒絕覆寫；同一份 scenario 搭配 --replay FILE 檢查事件順序、程式產生的效果與原紀錄是否相符。

| source | 模擬意義 |
| --- | --- |
| pr_comment | 已匹配 owner PR 監聽規則的留言，模型可回覆或提案 |
| issue_comment | 新 Issue 留言尚未被 Bot 巡查，模型不啟動 |
| issue_poll | 排程已取得 Issue 訊息或收據，模型讀取並摘要 |
| owner_chat | 操作者模擬 owner 對話；只可生成固定主機的 status／verify 模擬留言 |

來源由案例作者指定，用於測試，不構成身分驗證。相同 source/id/內容在一次場景內只處理一次；相同 ID 出現不同內容會報錯。PR 或輪詢即使誘使模型選擇派工，程式也會回報 blocked。每一筆場景獨立解讀，跨回合討論使用互動模式。路由依 [部署入口表](../README.md) 固定，異動主機時一併更新 fixtures 與路由。

## 與真實 Bot 對照

Grok Bot 側更新（2026-11-30）：真實行為以 [docs/grok-bot.md](../docs/grok-bot.md) 為準。PR 留言自動喚醒有 [#13 實測回執](https://github.com/fallrising/gatling/pull/13#issuecomment-7258905288)。Issue 留言不會即時喚醒，要等 Bot 電腦上的輪詢（設定約每 5 分鐘；該電腦可能休眠，延遲可到數小時）。此限制取自 [Bot 的 #17 回報](https://github.com/fallrising/gatling/issues/17#issuecomment-7258883512)，輪詢間隔與休眠延遲其後由 [#15 校準](https://github.com/fallrising/gatling/pull/15#issuecomment-7270306687) 更正；模擬巡查事件仍由測試注入。Grok 也在 [#15 取證回覆](https://github.com/fallrising/gatling/pull/15#issuecomment-7266622532) 說明真人單次批准的獨立查驗仍未證實。

與模擬器的主要差異：模擬器即時回覆，真實回執可能延遲或因背景批准卡過期而缺席；模擬器回覆是口語，真實回覆第一行為固定前綴「Grok Bot 收件確認」或「Grok Bot 協調回覆」；模擬器對 `owner_chat` 會立即產出 status／verify 派工，真實每筆派工都要 KC 在聊天中對該次操作明確核准。短時間沒有回執，不應判定為未喚醒。

每次新增能力可先在此取得結果，再挑一個會影響設計的案例送到 PR 做實際校準。

## PR 留言核定實驗 011

在 repo 根目錄執行：

```sh
python3 simulator/approval.py --compare runs/011-operation-approval/transcript.json
```

案例中的 actor_id 是模擬 GitHub 提供的身分欄位，owner 與 Bot 使用不同 ID。actor_id 不從留言文字解析。工作包綁定 repo、PR、head、主機、服務、動作與健康檢查；每次改版產生新編號，人以「核定 op-…」批准具體版本。每筆事件重新連線到案例專屬 SQLite ledger，以交易核對當前版本並認領。收據記錄實際獲准的計畫與留言 ID。本輪的模擬效果止於建立收據，沒有服務執行器。

[案例](approval-cases.json) · [結果、限制與下輪交接](../runs/011-operation-approval/README.md)

## Grok 看板助手單機試點

十張卡、私人總覽、原串草稿及單次送審使用獨立程序和 SQLite。執行方式、兩組延遲及故障收據見[試點結果](../runs/grok-board-assistant-pilot/README.md)。
