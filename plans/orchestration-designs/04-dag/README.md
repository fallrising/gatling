# 有界 DAG 實驗

在本機 Linux 上執行固定圖，觀察依賴如何控制啟動，以及排程器中斷後能否沿用已完成的工作。需要 Python 3.9 以上、SQLite 3.35 以上。圖中每個節點有唯一的 `id`、前驅清單 `deps` 和假 CLI 的 `argv`。支援 `["fake", "ok"]`、`["fake", "fail"]`、`["fake", "timeout"]`。

## 重現菱形圖的失敗分支

從本目錄執行以下命令。`build` 會列出拓撲順序、節點和版本雜湊。`run` 啟動後，A 成功，B 失敗，C 成功，D 跳過。結束碼 2 表示有步驟失敗、跳過或待確認，可用 `status` 查看每個節點與代次。

```sh
work=$(mktemp -d)
python3 dag.py build diamond.json
python3 dag.py run diamond.json "$work" demo
python3 dag.py status "$work" demo
python3 dag.py resume diamond.json "$work" demo
```

每張圖限 1–12 點。SQLite 在同一筆交易讀取前驅、計算可用名額並認領節點，每個 run 最多同時執行兩個假 CLI。每次呼叫上限 5 秒。遇到人工等待時，已啟動的呼叫會收尾。續行時若已有前驅失敗，其下游會逐層標為 `skipped`；新的呼叫要等所有待確認步驟處理完才會啟動。

## 中斷與驗收

每次啟動都在 run 目錄產生 `<node>.<attempt>.start.json`。假 CLI 以原子更名保存結果檔。續行時先核對 `graphHash`，再依 run、節點及代次對帳仍為 `running` 的步驟。同一個 run 的排程器和子程序持有本機檔案鎖；顯示 `coordinator busy` 時可稍後重試。SQLite 的 `step` 表保存排程狀態。

缺少有效結果或逾時的步驟進入 `waiting`。人工查核後可執行下列命令，將 `NODE`、`ATTEMPT` 換成 `status` 顯示的值。判定結果可填 `failed`、`succeeded` 或 `retry`。選擇 `retry` 後，下次認領會取得新代次。

```sh
python3 dag.py confirm "$work" demo NODE ATTEMPT failed
python3 dag.py resume diamond.json "$work" demo
```

由人檢查終態及啟動紀錄後，以 `python3 dag.py accept "$work" demo OWNER` 登記驗收者。這是本機操作紀錄，信任執行命令的人提供的名字。

## 配對重播

```sh
python3 -B -m unittest -v
python3 -B experiment.py "$work/paired"
```

兩組使用同八份 fixture、執行器、儲存方式、故障時點和 40 次呼叫額度。固定清單組依輸入順序逐一啟動，DAG 組等所有前驅成功才啟動。錯序數按實際啟動的節點計算：若其任一前驅當時尚未成功，即計一次。`crash` 案在 A 寫入成功收據、SQLite 尚記為執行中時以 SIGKILL 中斷排程器。報表內的毫秒數只量測自動續行；兩日人工接手耗時仍待實測。

[本次配對結果](../../../runs/04-dag/comparison.json) · [實驗紀錄](../../../runs/04-dag/run.json)

## 自動驗證

改動本實驗程式、執行紀錄或工作流程的 PR，以及合併到 `main` 的相關變更，都會觸發 GitHub Actions 的 **Bounded DAG experiment**。第一步用本機假 CLI 驗證排程、故障續行與等待確認的行為；第二步從空目錄重跑兩組各八個案例，比對已提交的比較報表。兩個自動續行耗時欄位須為非負整數，實測數值可隨主機負載變動。節點終態、實際啟動次數、錯序清單、驗收者與其餘欄位均須相符。可從本目錄執行 `python3 -B -m unittest -v test_dag test_replay` 重現兩步檢查。
