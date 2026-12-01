# 開發與驗證 agent 接力

本輪固定一張兩點圖：開發 agent 交付一個真實程式修改，驗證 agent 從該 commit 的乾淨副本獨立執行測試。任務是為原 DAG 的 status JSON 提供命令列小工具，列出所有待確認節點與 attempt，按節點 ID 排序。它可供接手者直接找出下一個需要確認的步驟。

驗收觀察為兩個不同的 agent 呼叫、開發交付的完整 SHA、驗證前乾淨的 Git 狀態和實際測試。開發結果落盤後中斷協調器，接續同一 run 應沿用該 commit，再次續行應為零派工。真實模型只用於明確啟動的本機實驗，原八組固定對照使用原假 CLI 與五秒上限。

## 重現真實接力

在 Linux 的這個目錄使用已登入的 Codex CLI、Git、GNU timeout 和 Python 3。這次實測使用 Codex CLI 0.172.0 和 gpt-6.2-sol。每個新 run 最多派發兩次，各限 180 秒。一般操作只需下面兩行；開發結束後，排程器會自行派發驗證。

```sh
state=$(mktemp -d)/handoff
python3 -B handoff.py "$state" --base 4098d07440ea0549253d6cdc2140bd3fededb64b
```

基準 commit 內有規格和測試；工作是新增同目錄的 `waiting.py`。開發 agent 在私有 clone 寫檔，協調器檢查 Git 差異只含指定檔案，再代為提交。驗證 agent 在另一個無遠端的乾淨 clone 以唯讀 sandbox 執行測試；成功收據需要獨立的 session 和測試命令成功的 CLI 事件。

故障演練時，在新 run 的第一個命令加入 `--interrupt-after-build`。開發收據落盤後程序會被 SIGKILL。執行 `python3 -B handoff.py "$state"` 會使用原交付 SHA 繼續驗證。再次執行可查閱終態。收據缺失或無效時會停在 `waiting`；變更執行器版本後續行會被拒絕。私有 state 目錄保存 SQLite、clone、收據和模型事件，提交的去識別摘要見 [實測證據](../../../../runs/04-dag-agent-handoff/live.json)。

## 使用交付的小工具

在原 04-DAG 目錄執行 `python3 dag.py status "$root" "$run_id" | python3 agent-handoff/waiting.py`，輸出按 nodeId 排序的待確認清單，例如 `[{"nodeId": "A", "attempt": 2}]`。

CI 從本目錄執行 `python3 -B -m unittest -v`。測試使用本機替身覆蓋中斷、收據異常、乾淨 checkout 及重複續行，並直接驗證已交付的 CLI。模型費用僅於執行真實接力時發生，實際金額未知。
