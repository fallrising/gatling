# 020 · 開發工作包

沿用 012 的純 Python 交付與獨立驗收，將 repo、來源工單、固定 SHA、規格、驗收檔與函式名稱移入有版本的工作包。驗收由 owner 工單觸發、hzv 自動喚醒 Codex、固定工具執行測試及獨立 oracle、回讀同一 PR 與收據。第二次對帳不得再啟動 Codex 或增加留言。

## 重跑

1. 在已啟用標籤路由的 hzv 從可信 checkout 執行 `ops/enable-development hzv 17`。安裝器將 mobile 與 development 指向同一個固定版本；部署位置寫入 `~/.local/share/gatling/mobile-routing.tsv`。需要停止新開發時，取消 mobile 的 `GATLING_DEVELOPMENT` drop-in，再 daemon-reload；已入列工作先排空。
2. 以 owner 在允許的 repo 建立新工單、套用唯一的主機標籤，例如 `gatling:hzv`。內文使用以下 JSON，將 issue 換成新工單號。來源 SHA 必須位於該 repo 的 main 歷史，spec 與 acceptance 都從該 SHA 讀取。此版本支持無網路、標準庫的純 Python 函式。
3. 將相同 JSON 存為 package.json，在 Gatling checkout 執行 `python3 -B ops/package.py preflight package.json` 讀取該 SHA 的規格、驗收 profile 與案例數，確認符合預期後，使用輸出的 package 摘要，用 owner 身分新增完整留言 `develop hzv <digest>`。共用 owner 認證的協調者也能提交，本輪即屬此情形。修改工作包內容需要新的 digest 與核定。
4. 標籤 listener 持久保存整份工作包；systemd.path 喚醒開發隊列。Codex 只生成 solution.py 與 test_solution.py。主程式在唯讀、無網路的 bwrap 內驗證至少一個實際測試與獨立 oracle，限定 git 可寫入的路徑，推送、回讀、清理 worktree、開 Draft PR 與回貼原工單。
5. 核對 PR 和收據的完整 head SHA。若 GitHub 已寫入但回應中斷，先查看 `~/.local/state/gatling/development/workspaces/<digest>/receipt.json`。對已有成功交付紀錄執行 `python3 -B ops/package.py reconcile <digest>`；主程式持有同一 worker 鎖，驗證遠端 head，找回原 PR／收據或補寫，保留先前 BLOCKED 記錄。

```json
{
  "version": 1,
  "kind": "python-function",
  "repo": "fallrising/gatling",
  "issue": 46,
  "source_sha": "3f79ddd8fa4e2f0f077d37dc781886c7d7cfcc16",
  "spec": "cases/C002-mkfk-committed-fetch.md",
  "acceptance": "runs/012-development/acceptance.py",
  "entrypoint": "committed_fetch"
}
```

本輪的 repo 授權範圍為 fallrising/gatling。輸出路徑由 issue/digest 派生；工作包沒有 shell 或任意寫入路徑欄位。GitHub 保留工作包、核定、PR 和收據。本機保留逐次 workspace 與 queue 收據。Codex 生成的測試檔開頭記錄生成階段未執行測試，主程式稍後實際執行兩項測試及獨立 83 項驗收。租約跨機接手和開發執行各有自己的驗收，這次開發由 hzv 單機處理。

### 022 後的驗收輸入

新工作可將 acceptance 指向核准路徑下的版本化 JSON，例如 `cases/twice.json`，內容為 `{"version":1,"entrypoint":"twice","cases":[{"args":[4],"expected":8}]}`。規格作者提供 1 至 256 個案例，執行器比對回傳值及輸入是否保持原樣。既有 C002 的 Python oracle 由程式核對固定 blob，採用對應的 83 個獨立案例。其他 Python oracle 需要先新增受信任的轉接或改用 JSON。對帳與人為重試分開；同一份摘要不會因為瞬時錯誤自動再次生成。
