# 使用手冊｜從共享工單接手兩個 repo

當前端和 API 同時改版，接手者需要知道該用哪次提交、接下來驗什麼、有哪些問題要由人決定。這個 Linux 單機範例會建立兩個合成 Git repo、一張 SQLite 工單、兩個獨立的接手程序。準備 Git 與 Python 3，本次離線重跑使用 Python 3.12.3。

## 重跑一次改版交接

從 Gatling 根目錄執行。每次給 `replay.py` 一個新目錄；報告和接手材料會保留在 shell 變數 `trial` 指向的位置。

```sh
lab=plans/orchestration-designs/01-blackboard
trial=$(mktemp -d)
python3 -B "$lab/replay.py" --scenario revised-spec --output "$trial"
python3 -B -m unittest discover -s "$lab"
```

打開 `$trial/shared/REQ-A/ticket.json`，從 `ticket.current_submission` 找到 S2，再按提交摘要讀 `artifacts/` 裡的候選檔。這個案例保留了已接受的 r2/S1，當前的 **r3/S2 尚待接受**。在 `$trial/report.json` 中檢查 `shared.response`，應為版本 `r3`、交接狀態 `ready`、下一步 `Run the v3 migration check.`、待決問題 `How long should v2 stay available?`、`accepted=false`。兩組的 `fields_correct` 各六欄都應為真。重播以退出碼 0 表示兩組都答對且各自在 600 秒內完成。專測共 23 項。

## 資料怎麼流動

工單資料庫決定目前候選與持有者。交接者應一併查看待辦、未決問題及獨立的接受紀錄。[資料流圖](DATA-FLOW.md)

## 接手卡住時

若工單顯示 `awaiting_submission`，請等這一版的候選；若為 `awaiting_handoff`，可查看已提交內容及接受狀態，但待辦和待決問題應保持空白。歷史工單裡的舊值不可補上這兩欄。另一名 worker 已接手時，舊世代的寫入會被拒，接手者應重新讀取權威工單。交給真人演練時只提供該組材料，答案檔及評分報告由主持人保管。

本例的速度來自本機 mock。另有真模型接手收據；真人隔日閱讀時間與共用 scheduler 接手仍待實測。[既有實驗收據](../../../runs/01-blackboard/) · [設計與整合邊界](SDD.md)

## 業務邏輯與程式審查

- **Claude Code Opus 5.5** 核對兩名 worker 的競領與過期寫入。審查順序會影響接手者。`Reviewer.accept` 可在 `handoff` 前接受目前的候選。我們離線重現後續交接被拒，工單也不能再領取。若接手者需要待辦與未決問題，應先完成交接再接受候選。
- **agy Neon** 指出工單一旦升版，舊效果可能再也查不回來。我們重現 `Blackboard.dispatch` 用舊版收到 `wrong_revision`、改用新版收到 `unknown_effect`；已送出但尚待確認的效果仍留在資料庫。改版前應先核對舊版 outbox，未知效果保留人工核對。

本節核對的程式版本為 [6688cd6](https://github.com/fallrising/gatling/tree/6688cd6cc8b9fee2f1eef0f237fda18d82e6c039/plans/orchestration-designs/01-blackboard)。
