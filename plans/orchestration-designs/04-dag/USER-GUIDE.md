# 使用手冊｜讓 DAG 遇到失敗時停在正確節點

用這個單機示範判斷某個工作是已執行、曾經失敗，還是因相依條件被跳過。範例圖包含 A、B、C、D 四個節點。B 和 C 都等 A，D 等 B 和 C。排程器為每個獲准執行的節點啟動一個本機假 CLI。環境需要 Linux、Python 3.9 以上、SQLite 3.35 以上，本次使用 Python 3.12.3 與 SQLite 3.45.1。

## 執行並接續同一張圖

從 Gatling 根目錄執行。這個案例刻意讓 B 失敗，`run` 和 `resume` 預期皆回傳 2。以下在兩次呼叫之後檢查這個退出碼。

```sh
lab=plans/orchestration-designs/04-dag
trial=$(mktemp -d)
python3 -B "$lab/dag.py" build "$lab/diamond.json"
rc=0
python3 -B "$lab/dag.py" run "$lab/diamond.json" "$trial" demo || rc=$?
test "$rc" -eq 2
python3 -B "$lab/dag.py" status "$trial" demo
rc=0
python3 -B "$lab/dag.py" resume "$lab/diamond.json" "$trial" demo || rc=$?
test "$rc" -eq 2
ls "$trial/demo"
python3 -B -m unittest discover -s "$lab"
```

`build` 應列出順序 A、B、C、D 與 `graphHash`。執行後和續行後都應看到 A succeeded/1、B failed/1、C succeeded/1、D skipped/0，斜線後方是 attempt。輸出目錄有 A、B、C 的 `.start.json` 與 `.result.json`，D 沒有啟動收據，`owner` 仍為 null。程式直接執行的這組專測有 12 項。

## 資料怎麼流動

SQLite 記錄節點與 attempt，結果檔保存這一次執行的收據。重啟時先對帳才放行後繼。[資料流圖](DATA-FLOW.md)

## 中斷時從哪裡接手

保留原本的圖、`trial` 目錄與 run ID，再執行 `resume`。版本摘要不同會拒絕續行；同一 run 仍持有檔案鎖時，需要等在途程序退出。若節點的結果遺失、身份不符或超時，`status` 會標示 `waiting`。操作者核對該節點與 attempt 的實際效果後，透過 `confirm` 指定 `failed`、`succeeded` 或 `retry`，再續行。每一輪只採納符合該次身分的收據。完整參數見[操作與確認](README.md)。

本機假 CLI 範例可離線反覆執行。另一個已記錄的兩節點試點用兩個獨立的真 Codex session 完成開發與乾淨環境驗證，再次續行的 agent 呼叫數為零；本手冊重跑的是離線路徑。04 經共用 scheduler 派給 05，以及過期 worker 的跨程序隔離，仍屬整合驗收。[真實執行收據](../../../runs/04-dag-agent-handoff/live.json) · [整合規格](SDD.md)

## 業務邏輯與程式審查

- **Claude Code Opus 5.5** 核對 `claim` 的前驅失敗傳遞，以及 worker 收據與 owner 接受紀錄分開保存。即使某節點失敗，終態仍可由人登記已審閱；判斷建置成功要看節點結果與測試。
- **agy Neon 與 Opus** 都指出真 agent 接力擴充的重試限制。以離線 fixture 使 build 停在 `waiting/1`，人工確認 retry 後續跑，重現 `perform` 再次 clone 到既有 build 目錄而停在 `waiting/2`，verify 仍為 pending。讀取前一步收據也固定指定第一次 build。基本 DAG 的假 CLI 可依原協定重試；擴充範例應保留故障目錄，不能承諾原地重試會成功。

本節核對的程式版本為 [6688cd6](https://github.com/fallrising/gatling/tree/6688cd6cc8b9fee2f1eef0f237fda18d82e6c039/plans/orchestration-designs/04-dag)。
