# 共享工單實驗

在 repo 根目錄執行。需要 Python 3 和 Git，使用本機 SQLite。第一個命令驗證協定，第二個命令建立合成的 frontend、api Git repo，交接後以同一個讀取程式重播兩組資料。

```sh
python3 -B -m unittest discover -s plans/orchestration-designs/01-blackboard -v
python3 -B plans/orchestration-designs/01-blackboard/replay.py
```

要自行接手，可在第二個命令加上 `--output /tmp/blackboard-trial`，指定空目錄。接手者只取得 `shared/REQ-A/` 或 `baseline/` 其中一組。十分鐘內回報規格版本、目前候選的 SHA-256、下一步與待決問題，另記耗時及向人求補述的次數。若需競領，每人最多嘗試兩次，仍無進展即交還 owner。計時結束後由主持人用 `answer.json` 核對。

## 工單怎麼讀

在共享組打開 `ticket.json`，從 `ticket.current_submission` 找到對應的 submission，依 digest 開啟同目錄的 `artifacts/<digest>`。這份候選清單包含兩個 repo 的 commit。當前規格的最後一筆 handoff 記錄決策脈絡、成果引用、下一步與待決問題。`acceptance` 保存複查者接受的提交。`outbox` 可查本機操作是否等待確認。

## 實驗邊界

`Blackboard` 由可信的本機驅動程式持有，負責建立工單、發給各角色綁定身分的介面及提供時鐘。worker 用 claim 取得世代，再呼叫 append、submit 或 handoff。每次寫入在 SQLite 寫交易內核對持有者、世代、規格與租約。複查介面接受指定的有效摘要。工單目錄是呼叫 project 時產生的唯讀快照，SQLite 保存權威狀態。這個同程序角色模型適用於離線協定測試。

兩組使用同一份狀態及候選。基線分兩份紀錄，共享組用一份工單。重播輸出的時間是程式讀檔與還原答案的耗時，人工補述次數固定為零。真人接手所需時間及維護工單的成本仍待實測。
