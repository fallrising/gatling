# 真人單次核定的證據

[簽署核准提案 #15](https://github.com/fallrising/gatling/pull/15) 想讓 worker 確認 owner 曾親自核定這一次操作。此頁記錄能查證的邊界，供選擇授權機制時使用。

| 證據 | 可判定的事 |
| --- | --- |
| Grok 官方卡片說明 | Auto Review 可自動放行；Allow once 放行本次；Always allow 可保存規則，讓後續類似操作自動執行。背景卡片未答覆可過期。[官方說明](https://docs.x.ai/grok-bot/approvals-security-and-privacy) |
| Routine 的 run history | 能觀察流程是否完成。僅憑成功狀態無法區別執行前由人按鍵或規則放行。[官方說明](https://docs.x.ai/grok-bot/skills-routines-and-automations) |
| 由 Bot 主機持有的 Ed25519 私鑰 | worker 可驗證簽章與派工內容一致。若 Bot 在未經人按鍵時仍能使用同一把私鑰，簽章本身不足以歸屬到人。 |
| 現有設定備份 | 保存設定與 routine；不包含批准事件、個人聊天或 audit 紀錄。[備份範圍](https://github.com/fallrising/kernel/blob/main/agents/grok-bot/SUCCESS.md) |

查閱的公開文件未提供讓獨立 VPS 驗證真人 Allow once 的事件格式、公鑰或唯讀查詢端點。此為未證實的能力。現役 Bot 的取證討論見 [#15](https://github.com/fallrising/gatling/pull/15#issuecomment-7266305127)。

## 下一個唯讀驗收的進入條件

先確認權威來源能區別人工一次同意、自動放行、拒絕與過期，並將核定者與具體請求關聯起來。worker 需核對完整操作（repo、主機、動作、版本、dispatch、到期），在可信狀態中一次性認領。由 Bot 自述、可自行寫入的 log 或同一 GitHub 作者欄位都不足以驗證真人單次核定。

能取得獨立事件時，以無批准零次、一次批准一次、重送或改目標零次驗收；缺少事件時，候選方案是 Bot 提案、owner 用獨立身分或持有人裝置核定、worker 驗證再執行。只評估可行性，不以 Bot 持鑰替代 owner 身分，不部署重啟或發布操作。

現役 Bot 已於 [#15 回覆取證](https://github.com/fallrising/gatling/pull/15#issuecomment-7266622532)。另可參考 [Cursor Enterprise OTel wire reference](https://cursor.com/docs/enterprise/opentelemetry-export/wire) 的 tool_decision；本帳號匯出權限、真人單次同意與完整派工參數的綁定仍待證實。
