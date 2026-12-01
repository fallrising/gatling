# 共享工單實驗

在 repo 根目錄執行。需要 Python 3 和 Git，使用本機 SQLite。第一個命令驗證協定，第二個命令啟動主持程式，從同一份合成的 frontend 與 api 狀態製作兩組資料，各自啟動一個全新的 mock 接手者。兩個命令都可離線執行。

```sh
python3 -B -m unittest discover -s plans/orchestration-designs/01-blackboard -v
python3 -B plans/orchestration-designs/01-blackboard/replay.py
```

## 自動主持與評分

基線組收到兩份工作紀錄，共享組收到一份工單，兩組都有相同的候選檔案。主持程式只複製該組資料到新的暫存工作目錄，執行受信任的本機 mock。每組的獨立程序都有 600 秒上限。兩組都結束後，主持程式才開啟答案檔，比對規格版本、候選 SHA-256、下一步、待決問題及該候選是否已接受。目前另外評分交接狀態，六個欄位分別核對。錯答、漏答、逾時與程序錯誤會讓重播命令以非零狀態結束。

輸出包含每組的原始回答與逐欄結果。收到補述請求時，主持程式只回覆固定的查閱規則，將問題與回覆記入 `clarifications`；`clarification_count` 統計實際請求。標準案例只有一份提交，多候選測試會走一次提問與回覆，並檢查接受紀錄是否對應當前候選。

| 報告欄位 | 計時範圍（秒） |
| --- | --- |
| `elapsed_seconds` | 從啟動接手程序到回答並退出，包含補述往返，逾時即停止 |
| `sender.handoff_seconds` | 交出方把摘要、決策、成果引用與待辦寫成一次交接的共同耗時 |
| `sender.packet_seconds` | 從相同狀態產生該組紀錄與候選檔的耗時 |
| `sender.total_seconds` | 共同交接加該組製作耗時；合成 repo 與候選的建立在計時前完成 |

要保存材料與 `report.json`，可在第二個命令加上 `--output /tmp/blackboard-trial`，指定空目錄。若另做真人接手，只交付 `baseline/` 或 `shared/REQ-A/` 其中之一，主持人保管 `answer.json` 和報告。每位接手者限時十分鐘；如需競領，每人最多嘗試兩次，無進展即交還 owner。

## 帶歷史紀錄的接手

`replay.py --scenario` 可選以下案例。它們透過 SQLite 服務實際建立提交與交接，兩組包含相同的新舊成果檔。接受動作由程式中的複查者替身執行。

| 案例 | 接手時可見的歷史 | 應辨認的狀態 |
| --- | --- | --- |
| `single`（預設） | 一筆 r2 提交 | S1 尚未接受 |
| `two-candidates` | r2 下 S1 與 S2 各有獨立的摘要、待辦與待決問題 | S2 是目前候選，已接受 |
| `revised-spec` | 已接受的 r2/S1 與交接紀錄保留在工單，r3/S2 有新的待辦與待決問題 | S2 是目前候選，尚未接受 |

例如以下命令產生改版案例，並以兩個 mock 自動接手。要驗證另一種歷史，換用 `two-candidates` 並指定新的空目錄。

```sh
python3 -B plans/orchestration-designs/01-blackboard/replay.py --scenario revised-spec --output /tmp/blackboard-r3-trial
python3 -B plans/orchestration-designs/01-blackboard/claude_trial.py /tmp/blackboard-r3-trial --model claude-haiku-5-5
```

歷史案例的報告會列出 `stale_fields`，記錄回答錯誤且與歷史值完全相符的欄位。主持人保管 `answer.json` 與 `history.json`，兩組接手者只取得各自的資料包。交出方的時間包含當前交接與產生該組完整資料包，歷史事件的建立在計時前完成。離線測試也會故意送入舊答案，驗證評分器確實能抓到過時欄位。

## 提交與交接之間的快照

在 `replay.py` 上加 `--checkpoint before-submit`、`after-submit` 或 `after-handoff`，選擇最後一位 worker 認領後、提交後或完成交接後的快照。預設跑完整交接。新版報告在既有五欄之外另記 `handoff_status`；舊報告維持原有五欄評分。

| 回報狀態 | 工單資料 | 欄位 |
| --- | --- | --- |
| `awaiting_submission` | 目前規格尚無候選 | `candidate`、`todo`、`question`、`accepted` 都填 JSON `null` |
| `awaiting_handoff` | 已有目前候選，尚無可對應的交接 | 回報候選摘要與實際接受狀態，`todo` 和 `question` 填 `null` |
| `ready` | 找到目前提交對應的交接 | 回報該次交接的待辦、問題與候選的接受狀態 |

同規格內，認領本身保留上一份有效提交。改版則清除目前提交。新寫入的交接綁定當時的 submission ID，讀取時同時檢查規格與成果引用。舊資料缺少該綁定時，僅在同規格中該摘要可唯一定位一份提交時採用。重用同一摘要時，舊交接可能無法歸屬，接手者會回報 `awaiting_handoff`。快照若截在交接前，報告中的本階段交接寫入時間為零。

## 用真實 LLM 接手

以下兩個命令先產生固定材料與 mock 報告，再以已登入的 Claude Code CLI 跑一次相同對照。第一個命令需要一個空的輸出目錄。第二個命令會將合成材料送往模型服務；CI 平時只跑離線測試。

```sh
python3 -B plans/orchestration-designs/01-blackboard/replay.py --output /tmp/blackboard-llm-trial
python3 -B plans/orchestration-designs/01-blackboard/claude_trial.py /tmp/blackboard-llm-trial --model haiku
```

每組以全新對話取得該組紀錄和候選檔的文字，使用相同提示，關閉工具及歷史對話載入。若模型要求補述，主持人重送該組材料與該組已發生的問答，計時沿用同一個十分鐘期限。兩組結束後才讀取答案評分。`claude-report.json` 保存逐欄結果、原始回答與 CLI 用量。接手耗時包含 CLI 啟動及網路往返；交出方沿用製作這批材料時的量測。

要在同一份材料上比較多次接手耗時，可指定輪數與模型全名。例如：

```sh
python3 -B plans/orchestration-designs/01-blackboard/claude_trial.py /tmp/blackboard-llm-trial --model claude-haiku-5-5 --pairs 6
```

奇數輪先跑基線，偶數輪先跑共享，每次接手都開新對話。`claude-pairs.json` 保存每輪順序、兩次原始回答與逐欄評分，包含失敗結果。`shared_minus_baseline_seconds` 是同一輪共享組耗時減去基線組耗時，負值代表該輪共享組較快。材料只製作一次，各輪沿用同一筆交出方計時。

## 工單怎麼讀

在共享組打開 `ticket.json`，從 `ticket.current_submission` 找到對應的 submission，依 digest 開啟同目錄的 `artifacts/<digest>`。這份候選清單包含兩個 repo 的 commit。目前提交所對應的 handoff 記錄決策脈絡、成果引用、下一步與待決問題。`acceptance` 保存複查者接受的提交。`outbox` 可查本機操作是否等待確認。

## 實驗邊界

`Blackboard` 由可信的本機驅動程式持有，負責建立工單、發給各角色綁定身分的介面及提供時鐘。worker 用 claim 取得世代，再呼叫 append、submit 或 handoff。每次寫入在 SQLite 寫交易內核對持有者、世代、規格與租約。複查介面接受指定的有效摘要。工單目錄是呼叫 project 時產生的唯讀快照，SQLite 保存權威狀態。這個同程序角色模型適用於離線協定測試。

本次計時使用單調時鐘，單位為秒。所得結果描述固定案例的 mock 接手與自動製作資料所需時間。真人閱讀、撰寫決策及詢問同事的耗時仍待實測。
