# 029 · 無人值守交付後的整體審查

從 028 合併版本檢查派工、授權、驗收、重試、工作區、跨機接手及 Grok 入口。由 Claude Code Opus 5.5 靜態審查，再按原始碼與實驗收據核對發現；列出下一輪可獨立驗收的修正。

## 固定值與實際權限

| 誰決定 | 現行來源 | 已驗證的範圍 |
| --- | --- | --- |
| 工單與工作內容 | owner 開工單，正文指定 issue、來源 SHA、規格、入口與驗收檔；安裝時另指定舊工單信箱 | #66 是新建工單。mobile.tick 同時掃描主機標籤和安裝時指定的舊信箱。開發只在 discovery 找到的工單生效 |
| 由哪台機器接單 | 主機 ID 與開發開關來自部署；開發工單須有唯一相符的 gatling 標籤 | 028 的常駐開發 worker 在 hzv。de-1、hzd 有唯讀操作的驗收，開發容錯仍待實驗 |
| 可以批准什麼 | 程式限定 repo、owner、工作包版本與工種；批准綁定留言和摘要 | GitHub 能查帳號和批准內容。共用 owner 身分的程式也能留下相同來源的留言 |
| 如何判定完成 | owner 選定規格和驗收；worker 核對固定來源並以隔離程序執行案例 | C002 使用固定 blob 的 83 案；其他純函式可提供版本化 JSON。PASS、PR 與 head 可在 GitHub 核對，逐次執行證據在 hzv |
| 誰負責接手 | 開發隊列使用本機 worker.lock；019 的 SQLite 租約另處理跨機唯讀示範 | 開發的全新工作區、清理與後段對帳已實測。任意開發在兩機故障轉移尚待新協議與驗收 |
| Grok 的角色 | 觀察事件、整理或轉交。協調與執行各有自己的入口 | 028 自動交付使用 GitHub 留言及 hzv 常駐服務。Grok 對該次交付沒有必要依賴 |

## 查證方式

1. 在 028 合併 SHA 讀 docs/architecture.md、mobile、package、workspace、console、queue、019 仲裁、012 launcher、oracle 與安裝腳本。
2. 從 [#66 的終態收據](https://github.com/fallrising/gatling/issues/66#issuecomment-7277846087) 核對 [交付 PR](https://github.com/fallrising/gatling/pull/67) 和 [里程碑 PR](https://github.com/fallrising/gatling/pull/65)。runtime 與 workload 的 SHA 分見 028/run.json。
3. 在 Linux worker 的獨立 checkout 分別執行 unittest discover -s ops、-s runs/005-queue-01、-s runs/019-offline。三組分別通過 34、6、2 項，這輪不重新派發產品工作。

## Opus 5.5 的發現與修正順序

Claude Code 單次、無工具靜態審查；回應的 modelUsage 確認 claude-opus-5-5。以下優先序以現有單 owner、hzv 開發試點為範圍。程式判讀與暫存狀態重現由 Codex 完成，其他故障仍待個別實驗。

| 次序 | 觸發條件及影響 | 可獨立驗收的修正 |
| --- | --- | --- |
| 1 | 已結案摘要收到新的批准。admit 記 accepted，restore_admission 先寫 approval 才檢查 receipts；沒有回貼，舊工作也可能失去 legacy 回讀資格。以暫存 receipt 重現了新增 approval、零入列、無回覆 | 對同摘要的新留言回覆目前狀態，保留原批准及收據。測 pending、PASS、BLOCKED 與 legacy，重播後一則回貼、零次新增生成 |
| 2 | PASS 已貼出，但 publish_comment 回讀失敗。process_item 記為 BLOCKED，report_blocked 使用另一個 marker，可形成互相矛盾的公開回覆 | 注入 POST 成功後 GET 失敗。以已存 head、驗收及遠端效果完成對帳，驗收唯一 PR、唯一 PASS 和可追查的本機補登 |
| 3 | 生成的單元測試先經 deliver.sandbox，check_output 會把輸出收到記憶體；oracle 的限制只套用到後段 | 為單元測試設定輸出、記憶體、時間與子程序限制；在隔離 fixture 用低限額驗證超限能結案，後續正常工作仍可執行 |
| 4 | issue_package 將 JSONDecodeError 轉業務錯誤，但 admit 和上層逐筆隔離沒有處理 RecursionError。解析異常可讓該輪其餘工作延後 | 在解析邊界將例外轉成可回報的無效工單。以 mock 解析異常驗收一則拒絕，且同輪可處理下一件工作與 maintenance |
| 5 | build 階段失敗集中顯示 workspace held。console.development_job 只列少數 workspace 欄位，值班仍須翻主機檔案 | 保存有界的 generate、unittest、oracle、push 階段與退出狀態，用受控失敗查驗工單與本機操作台，詳細輸出留在主機 |

新批准是否能授權第二次生成、是否允許跨機開發，以及 Grok 是否取得與本人可區別的身分，均涉及 owner 的框架決定。本輪沿用每個摘要一次生成。優先修正第一項，再做交付後段對帳；其他三項可在獨立 checkout 並行準備。
