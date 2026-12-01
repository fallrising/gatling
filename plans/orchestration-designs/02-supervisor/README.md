# 重跑 02-supervisor

從 repo 根目錄執行以下命令。Python 3 標準函式庫已包含所需工具。每次對照請使用新的暫存目錄。

```sh
lab=plans/orchestration-designs/02-supervisor
python3 -B -m unittest discover -s "$lab" -v
work=$(mktemp -d)
python3 -B "$lab/experiment.py" --compare "$work"
diff -u runs/02-supervisor/comparison.json "$work/comparison.json"
```

兩組使用同一份子題、替身輸出和 reviewer rubric。基線共用一名 worker 與 root 的 1,000 步；試驗組分別預留 200、300、500 步。兩組依同一順序執行。步數計入 worker 的每次提交，包含被退回的版本。審查另計次數。這個 fixture 能驗證委派和驗收協定；實際模型費用、延遲與平行加速需另行量測。

## 查驗一次執行

在 `$work/bounded`，從 `supervisor_root.json` 讀取上限，從 `task_tree.ndjson` 對照父子預算和實耗，從 `delegate_log.ndjson` 查預留結果。`worker_outbox/` 保存每次提交的任務、指派範圍、base 與內容；以 job 和 revision 對照 `review_queue.json` 的收據。摘要第一版漏列 api，第二版有自己的審查。負向測試另建暫存資料庫，避免影響對照組數字。

每個實驗組的 `state.sqlite` 在單一交易內保存每次狀態轉移。相同 request_id 和內容可重送；版本競爭時讀回父版本後再試。審查者按收據讀取固定版本，只有主管能用當前版本的通過收據關閉工作。角色以本機測試介面區分，使用同一程序與檔案權限。

匯出命令可在中斷後重建整組讀取用檔案。一次匯出期間暫停資料庫寫入，每個檔案各自原子替換。

```sh
python3 -B "$lab/experiment.py" --export "$work/bounded/state.sqlite"
```
