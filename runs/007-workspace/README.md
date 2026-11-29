# 007 工作區收尾

驗收一個已推送的乾淨交付與一個含未追蹤重現檔的工作區。保留獨立收據，驗證資料後僅回收本實驗所建立的工作區。

## 使用與驗收

在 Gatling 固定 checkout 執行 `python3 ops/workspace.py ATTEMPT FULL_SOURCE_SHA REMOTE_BRANCH COMMAND [ARGS...]`。只由可信協調者傳入已核定的前景命令；手機工單仍限既有的 status 與 verify。此輪不代管自行 daemonize、共享或跨主機的工作區。

每個新 attempt 在 ~/.local/state/gatling/workspaces/ 下保存 src、output.log 與 receipt.json。程序結束後核對 git 註冊位置、同群組殘留程序、索引與工作樹、ignored/untracked，以及 origin 指定分支完整 HEAD。驗證成功才透過 git worktree remove 回收本次 src。log 與收據保留於服務帳號的私有目錄；失敗、未推送、遠端不可讀、狀態未知或含過程檔時保留 src。中斷後從收據最後狀態與 git worktree list 接手，重複 ID 不覆寫。現有私人工作區與服務安裝不在清理範圍。

此入口是供開發工作採用的前景 launcher。005/006 的固定唯讀工作包繼續使用各自已驗證的入口。要新增手機可觸發的開發任務，需另定工作類型、交付分支與授權。
