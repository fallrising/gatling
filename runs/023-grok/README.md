# 023 · Grok 公開收件確認

依 main 上 #55 的行為契約，只測 PR 事件的公開回執。固定 fallrising/gatling、owner 作者、探針與原始觸發留言；本輪請求僅為收件確認。用歷史已回執的 #13 與未見回執的 #48 作對照。記錄查詢時點、識別碼、觸發留言和符合條件的回執連結。Bot 內部喚醒、審查卡、真人核定各有自己的證據來源。

## 唯讀重查

從已登入 gh 並可讀 Gatling 的 checkout 執行，參數依序為 PR 編號、原始留言 ID、探針識別碼。每次重查會讀取全部分頁。

```sh
python3 -B ops/grok_ack.py 13 7258894282 gatling-003-pr-live-02
python3 -B ops/grok_ack.py 48 7273198576 gatling-021-pr-live-01
python3 -B ops/grok_ack.py 56 7275448987 gatling-023-ack-01
```

| 結果 | 可觀察到的證據 |
| --- | --- |
| public_reply_observed | 同一 PR 較晚的 owner 留言，首行使用指定前綴，五個欄位齊全，識別碼與觸發 permalink 精確相符 |
| not_observed | 查詢當下未見可關聯的格式化回覆。Grok 是否已收到事件、審查卡是否過期，都須由 Grok 端查證 |
| incomplete_public_reply | 已配對識別碼與原始留言，但仍有缺少或重複的必要欄位 |
| multiple_public_replies | 有多則符合條件的公開留言，保留各連結供覆核 |

reported_wake 與 reported_time 是留言自述。GitHub API 提供留言作者、連結及實際發布時間；共用 fallrising 帳號無法區分是哪個 client 發文。既有 #49 為 021 的派工觀察工單，023 不向它發命令。
