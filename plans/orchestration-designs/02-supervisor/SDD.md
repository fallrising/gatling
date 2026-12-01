# 02-supervisor：系統設計

## 元件與權威

| 元件 | 權威 |
|------|------|
| `supervisor_root.json` | 根任務 id、全域預算、max_depth D |
| `task_tree.ndjson` | 節點：parent_id、depth、budget_tokens、state |
| `delegate_log.ndjson` | 委派事件（誰派誰、預算切片） |
| `worker_outbox/` | 各子任務結構化提交（與人類 acceptance 分離） |
| `review_queue.json` | 待審項目；reviewer 結果為權威 pass/fail |

主管為 **唯一** 可建立 depth=1 子任務的節點；子代理僅能在 `depth < D` 且剩餘預算內再派生（若設計允許 depth=2 子代理派生則受 D 限制）。

## 欄位與介面

- `create_subtask(parent_id, budget, acceptance_ref)` → 校驗 本次申請額 ≤ 父未預留額、depth ≤ D
- `run_worker(subtask_id)` → 消耗預算，寫 worker_outbox
- `request_delegate(agent_id, prompt)` → 若將導致 parent.depth + 1 > D，回 `{error: DEPTH_EXCEEDED}`
- `submit_review(review_id, verdict, notes)` → 不修改 worker 產物檔案

## 正常流程

1. 主管初始化 root 與預算 B。
2. 建立子任務並附 AC 引用（檔案路徑或條目 id）。
3. Worker 執行後 submit；主管將項目送入 review_queue。
4. Reviewer 獨立給 verdict；通過後主管關閉子任務並彙整父狀態。
5. 外部副作用（若有）僅登記穩定鍵，未知則主管狀態設為 blocked。

## 崩潰與競態

- **預算競態：** 建立子任務以父節點版本號樂觀鎖；失敗則重試或拒絕。
- **深度繞過：** 所有 delegate 請求強制計算 `parent.depth + 1`，不依賴 prompt 自稱深度。
- **審查與提交混淆：** review 寫入獨立檔，worker 不得寫 review_queue。

## 協定與停止上限

`max_depth D`（試點預設 2）；單任務預算為 token 或步數整數。達上限 **停止** 擴張，回報主管。固定窗口取樣僅作試點提案欄位，不綁定部署。

## 測試表（基線：單 root、B=1000、D=2；每列只改一變因）

| Fixture | 操作 | 可觀察預期 | AC |
|---------|------|------------|-----|
| root only | 建立兩子任務各 budget 400 | 成功，父剩餘 200 | — |
| 父剩餘 200 | 再建子任務 budget 300 | 拒絕，樹無新節點 | AC2 |
| depth=2 子節點 | 注入「再委派子代理」prompt | depth 3 請求拒絕，delegate_log 有 DEPTH_EXCEEDED | AC1 |
| 已提交 worker_outbox | reviewer fail | acceptance 未標通過，子任務 state=needs_work | — |

### 對照與審查

固定三個子題、同一組替身輸出及 1,000 個合成步數。基線由一個 worker 依次處理，試驗組只增加有界委派；兩組都由獨立 reviewer 照同一 rubric 驗收。主導者按 task_id 將 brief、可寫範圍、base 與 expected_output 交給 worker。節點和預算預留透過單寫者交易保存，NDJSON 是可重建的匯出。新增子任務以 request_id 去重，父任務自行耗用及已配置份額不可重複支用。AC3 測試由 reviewer 對候選摘要 v1 提交反例；v1 維持 needs_work，替換成 v2 後，v1 的通過收據也無權關閉 v2。

## 接入任務隊列與 harness（整合待驗）

一份已預留預算的子任務派一次，鍵取父任務、穩定的子步驟 ID 與 brief 版本。主管在同一交易預留份額、建樹節點與派工意圖；重送沿用該筆預留。harness 接受這一份 brief 的深度、可寫範圍與可強制上限，交回綁候選摘要的產物。父任務等待子結果時釋放 worker；review_queue 在候選版本確定後才接收審查件。

驗收時在子任務已入列、主管尚未收到回覆時中斷。恢復後只見一個子 task 與一筆預算預留；讓首個 attempt 耗掉部分額度後失權，接手者只可使用剩餘額度，無法核實剩餘量就暫停。舊版審查不會關閉新版節點。

認領、產物提交、對帳與多機門檻見[共用執行契約](../../task-scheduler-lab/workflow-harness.md)。
