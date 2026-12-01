# 08-swarm 設計文件

## 元件
- `planner`：讀 `tasks.jsonl`，依依賴與衝突分組，寫排程。
- `worker-pool`：上限 3 個活躍 worker，本地執行假任務並扣 `token_meter`。
- `integrator`：彙整提交至 `results/`，產 `integration-report.json`。
- `token_meter`：唯一預算權威。

## 權威
`token_meter` 為停止的權威；`integration-report.json` 為提交狀態權威；人類簽核寫於獨立 `acceptance.json`，與提交分離。

## 欄位與介面
子任務：`{task_id, repo, est_tokens, deps[]}`；提交：`{submit_id, task_id, patch_path, tokens_used}`；報告：`{done[], pending[], budget, stopped_at}`。介面：`schedule(tasks)`、`run_pool(cap=3)`、`integrate()`。

## 正常流程
planner 排程 → worker 群平行執行、逐筆扣預算 → integrator 彙整 → 輸出報告，`acceptance.json` 留空待人簽。

## 崩潰與競態
worker 崩潰：其任務標 `failed`，不阻塞其餘；提交經 outbox 本地原子記錄，外部匯出以 `submit_id` 查回，未知即停止。預算扣減在取任務前原子檢查，杜絕超支競態。

## 協定與停止上限
活躍數 ≤ 3；總 token ≤ 預算，觸頂降級：停派新任務、輸出 `done[]` 部分結果與 `pending[]`，不崩潰。

## 測試
| fixture | 操作 | 可觀察預期 | AC |
|---|---|---|---|
| 基線 8 任務、滿額預算 | 跑完整輪 | 全數完成、`accepted` 全 null | AC2 前半 |
| 同基準僅改預算為 10% | 灌入大任務 | 硬停於預算內，輸出部分結果與 pending 清單 | AC1 |
| 每 tick 採樣 worker 數 | 全程監測 | 任一採樣點活躍數 ≤ 3 | AC2 後半 |
| 一 worker 中途崩潰 | 重跑 | 該任務標 failed，其餘照常彙整 | 崩潰路徑 |

### 規劃層級與整合權

根 planner 劃兩個互斥模組子樹，各有一位只負責自己模組的子規劃者，子規劃者產葉任務。根記錄 path_owner、base_digest 與契約版本；同一路徑被兩棵子樹要求時暫停該路徑，由整合者決定串行順序或重切。葉工作僅在獨立候選目錄產生 patch。整合者依固定依賴序套到同一份基底、執行全局 fixture；只有該候選通過才可標 submitted。AC3 故意令兩樹修改同一介面且局部檢查各自通過，全局不相容應保留兩份候選和衝突紀錄，禁止標整體通過。

預算是可強制的合成工作單位，按硬上限先預留再啟動，絕不以預估值充當硬限制。標準 100 單位，10% 壓力組固定首項需 6、其餘每項 6，可完成一件再停。完整 A/B 固定 8 個任務、100 單位與 3 個工位，唯一變因是平面或兩層規劃；另作 10% 故障試驗。分列規劃、整合與衝突返工時間。
