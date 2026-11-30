# 035 · Grok 從 PR 讀回既有交付

## 產品決策

owner 應只需看一則協調回覆，就能知道工作目的、批准範圍、實際交付與是否還有待決事項。這輪使用既有已結案工單，只檢查 Grok 的 PR 事件與公開協調回覆。

## 程式變更

沿用 023 的唯讀收件檢查，將 PR 事件的識別與工單、批准、終態收據及交付 PR 對照。保存可重跑的步驟與精簡 metadata。

## 驗證結果

等待本輪觸發留言及可配對的公開回覆。完成後補入驗證結果與最新提交的 CI。

## 重跑與判讀

1. 先讀 [PR 事件](https://github.com/fallrising/gatling/pull/76#issuecomment-7284181758)。既有請求以 permalink 與識別碼關聯，重開對話時直接讀回它。
2. 在本輪 checkout 執行下列唯讀命令。它會讀完 PR 留言分頁。來源工作包的實驗紀錄提供預期的批准、最終收據與交付 PR 的連結。

   ```sh
   python3 -B ops/grok_ack.py 76 7284181758 gatling-035-handoff-01 --delivery-run runs/028-unattended/run.json
   ```

3. 尚無唯一回覆、只有收件確認或缺少連結時，保留原 PR 與探針。出現 ready_for_content_review 時，讀取該則回覆，人工核對目的、hzv 執行範圍、實際終態及 KC 接下來需要做的事。GitHub 上的共用帳號只能證明公開留言內容。內部喚醒時間及審查卡狀態由 Grok 端提供。
4. 從 #66 原工單讀取批准與 PASS 收據，確認摘要、交付 head、PR 與批准 permalink 一致；在 #67 核對合併狀態與 head。驗收完成後補登事件與回覆連結，在本 PR 本文附上最終 head 的 CI 結果後合併。
