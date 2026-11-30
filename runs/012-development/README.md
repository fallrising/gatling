# 012 工單到 Draft PR

工單 #29，固定 C002、hzv 與 007 的 managed worktree。Codex 產生 solution.py 和 test_solution.py。程式執行固定驗收後推到 lab/012-development 並開同一張 Draft PR。owner 已在對話核定此實驗，中控代送 GitHub 指令。計算從核定到交付期間人工指路與中控補救的次數。

## 實際流程

1. Claude Opus 5.5 以一次限時無工具複核建議凍結獨立 oracle、釘住核定、隔離生成物並在回收前核對遠端 PR。沿用 C002 原規格的有效輸入範圍；未納入越界 hw 或非整數 offset 等新增規則。
2. 中控預先發布 deliver.py、驗收程式與固定分支；在 hzv 的 ~/.local/share/gatling/012 以凍結 SHA 啟動一次性 systemd user worker，等待本 Issue 的固定核定留言。這部分屬準備時間。
3. 收件後由 gpt-6.2-sol 全新 ephemeral Codex session 產生兩份受 schema 約束的檔案。worker 寫入 007 管理的 worktree，於無網路、唯讀掛載的 bubblewrap 環境執行測試。通過後推送、開 Draft PR 並回讀 head，再由 workspace launcher 回收 src，保留本機日誌與收據。
4. 核定到 Draft PR 為 21 秒，核定到 Issue 收據為 25 秒。獨立 Codex reviewer 從工單、固定規格和實作 SHA 判定 ACCEPT；指出測試檔自述未執行與 worker 實測不符，送審收尾移除該句。de-1 全新 checkout 獨立重跑兩組測試皆通過。

## 重播與覆盤

從實作 SHA checkout，在 runs/012-development 執行 python3 -B -m unittest discover -v 與 python3 -B acceptance.py。收據與核定 permalink 在 run.json。核定使用共用 fallrising 身分，由中控依此對話授權代貼；本輪沒有測真人身分歸屬。工單與工作類型、目標分支、服務及 attempt ID 均固定。此入口用於復現本輪流程，新增工單前另分配 attempt 與派工資料。中途故障接手與泛用常駐開發派工需另做對照。
