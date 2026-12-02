# 使用手冊｜拆分預算，退回錯誤版本

當一件工作可拆成範圍明確的子題時，可用這個試點驗證主管能否限制委派深度及預算，並讓另一個角色審查每一版提交。固定案例要盤點依賴、找出 patch 影響的呼叫端、列出需回歸測試的入口。準備帶 SQLite 的 Python 3，本次使用 Python 3.12.3 與 SQLite 3.45.1。

## 執行固定的兩組工作

在 Gatling 根目錄執行。每次使用新的暫存目錄。

```sh
lab=plans/orchestration-designs/02-supervisor
trial=$(mktemp -d)
python3 -B "$lab/experiment.py" --compare "$trial"
diff -u runs/02-supervisor/comparison.json "$trial/comparison.json"
python3 -B -m unittest discover -s "$lab"
```

輸出的 `baseline` 由單一 worker 處理三個子題；`bounded` 依序預留 200、300、500 個合成步數。兩組都應有 `jobs=3`、`first_pass=2`、`reviews=4`、`rework=1`、`steps=1000`、`root_state=closed`。本次 `diff` 無差異，11 項專測通過。這組數據可判定委派規則是否生效，實際模型費用或平行加速需要額外量測。

## 資料怎麼流動

沿任務樹查父節點的可用預算，再依工作、候選版次與審查收據判定是否結案。[資料流圖](DATA-FLOW.md)

## 從收據查出誰需要重做

打開 `$trial/bounded/review_queue.json`，查看 `summary` 的 revision 1 與 2。第一版只列 `cli`，收據標示 `fail` 並指出預期還有 `api`；第二版另行取得 `pass`。用 `job` 和 `revision` 對回 `worker_outbox/` 的候選檔，再到 `task_tree.ndjson` 檢查預算與耗用。報表中的 `accepted` 是固定審查規則通過件數，產品上線或人工簽核需另外留證。

若匯出中斷，沿用上一步的 `trial`，從原始資料庫重建檢視。

```sh
python3 -B "$lab/experiment.py" --export "$trial/bounded/state.sqlite"
```

同一程序中的角色共同使用本機檔案權限。共用執行隊列的子任務派發、跨 worker 接手與剩餘預算核對另有整合驗收。[完整設計](SDD.md) · [既有對照收據](../../../runs/02-supervisor/comparison.json)

## 業務邏輯與程式審查

- **Claude Code Opus 5.5** 核對深度上限、父預算與收據版次。合法建立的子節點若還沒分配工作，`finish_root` 會回 `WORK_OPEN`。我們重現主管補指派、子工作完成獨立審查後，全樹可以結案。固定輸出的配對實驗可比較流程開銷，無法據此判定委派讓答案更準。
- **agy Neon** 發現 `Worker.request_delegate` 在節點仍有其他工作時，未核對發起委派的那份工作是否已接受。我們重現同節點的第二件工作未完成時，第一件已接受工作的 handle 仍能新增深度 2 的子節點、預留 50 單位。深度與預算限制仍生效，已接受工作的 handle 應停止使用。

本節核對的程式版本為 [6688cd6](https://github.com/fallrising/gatling/tree/6688cd6cc8b9fee2f1eef0f237fda18d82e6c039/plans/orchestration-designs/02-supervisor)。
