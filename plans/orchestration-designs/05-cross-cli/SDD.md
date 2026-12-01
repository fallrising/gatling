# 05-cross-cli：系統設計

## 元件與權威

| 元件 | 權威 |
|------|------|
| `orchestrator.json` | 步驟序、cli_id、timeout、預算 |
| `adapters/<cli_id>.yaml` | 命令模板、stdout 解析規則 |
| `schema/cli_result.v1.json` | 正規化欄位定義（**唯一**跨 CLI 契約） |
| `run_log.ndjson` | 每步 raw exit、stderr、normalized 結果 |
| `supervisor_state.json` | 當前步、blocked 原因 |

權威：**不得**以適配器「修復」exit≠0 為成功；normalized `status` 由 exit + 解析結果聯合判定。

## 欄位與介面（CliResult v1）

- `cli_id`, `step_id`, `exit_code`（必填）
- `stderr_raw`（必填，可空字串，不可省略）
- `stdout_raw`, `payload`（解析成功時物件，否則 null）
- `status`: `success` \| `error` \| `parse_error`
- `effect_keys[]`（可選，外部查回用；未知則 orchestrator 停）

介面：`invoke(step_id)` → 執行假 CLI、寫 run_log、`aggregate()` → 回主管摘要。

## 正常流程

1. 主管載入 orchestrator 與 adapters。
2. 對每步 subprocess（或腳本 fixture）擷取 exit、stdout、stderr。
3. 適配器填 CliResult；success 時將 `payload` 傳入下一步輸入檔。
4. 任一步非 success 則後續步 **不執行**，狀態 blocked。
5. 人類驗收讀 run_log，與 worker 自動提交分離。

## 崩潰與競態

- **半截 JSON：** 解析失敗 → `parse_error`，等同 error 停線。
- **stderr 被吞：** 測試斷言 run_log 與 CliResult 均含原文。
- **超時：** 標 `error`，exit 記為約定 sentinel（如 124）。

## 協定與停止上限

步驟超時、最大步數、單次 stdout 大小上限列為試點配置。外部效果僅登記 effect_key；查回未知則停止。outbox 若存在僅保證本地原子 append。

## 測試表（基線：兩步線性編排、兩個 mock CLI；每列只改一變因）

| Fixture | 操作 | 可觀察預期 | AC |
|---------|------|------------|-----|
| planner=success JSON | 執行 step1 | status=success，payload 有 plan | — |
| refactor=success | 執行 step2 | 輸入含 step1.payload | AC2 |
| planner 回 exit 0 空 stdout | step1 | parse_error 或 error，step2 未跑 | — |
| mock_cli_fail：exit 1 + 半截 JSON | step1 | aggregate=error，stderr_raw 完整 | AC1 |
| step1 success | step2 執行前拔插未知 effect_key | supervisor blocked，無 step2 | 停止上限 |

### 切換執行者

能力清單以 CLI 與版本為鍵，登記支援的輸入格式、resume 與取消方式。接手包帶 task_id、attempt_id、base、規格版、可寫範圍、產物摘要和未決問題。接手者在乾淨工作目錄先查版本再讀資料。基線與試驗組均傳同一份接手包；只將第二段的執行介面從本機假 CLI A 改為 B，每段 5 秒、輸出各限 64 KiB，超限停止。exit 非零優先記 error 並保留 parse_error 細節；exit 零但格式缺失才以 parse_error 結算。AC3 以不支援 resume 的 B 處理第二步，只讀接手包取得同一版本，缺少必要 artifact 即 blocked。

## 接入任務隊列與 harness（整合待驗）

每個外部 CLI 步驟對應一次有界 harness 呼叫，承接上游的邏輯工作鍵。04 的 DAG 節點若正好對應此步，兩者共用 task 與 attempt，adapter 不另入列。獨立線性流程以 run、step_id、固定輸入版本識別工作。worker 按已批准的 CLI／版本、參數模板、冷啟動或 resume 能力啟動程序，傳入獨立目錄；捕捉 exit、原始 stderr、限量 stdout 及測試收據。保留 CliResult v1，由外層回報附上世代、版本與產物摘要。

驗收時令 A 超時、B 冷啟動接手已確認可重算的步驟。只有 B 的有效且可解析結果能推進；exit 0 但產物或必要測試收據缺失時停止。遇未知效果時先查回，owner 從收據能辨別解析失敗、測試失敗與舊世代拒收。[首個 DAG 呼叫方](../04-dag/SDD.md)

帶不可重放動作時，啟動前先登記效果意圖；若 CLI 已啟動而 worker 在提交前崩潰，接手者只查證，啟動計數應維持一次。認領、產物提交、對帳與多機門檻見[共用執行契約](../../task-scheduler-lab/workflow-harness.md)。
