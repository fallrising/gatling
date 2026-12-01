# 10-agent-simulation 設計文件

## 元件
- `authoritative-engine`：唯一時序與狀態權威，逐 tick 推進。
- `agent-runtime`：代理決策僅可讀引擎視圖與回應快照快取 `responses.cache`。
- `event-logger`：append-only 寫 `events.jsonl`。
- `repro-checker`：比對 hash、偵測 wall-clock 汙染。

## 權威
引擎為模擬狀態唯一權威；`events.jsonl` 為結果唯一權威存證；代理不得直接互改狀態，一律經引擎裁定。

## 欄位與介面
事件：`{tick, agent_id, action, payload, tick_seed}`；快取鍵為下節定義的版本化摘要；引擎介面：`run(seed, agents, ticks)`、`hash_log()`。

## 正常流程
載入 seed 與快取 → 引擎逐 tick 派發視圖 → 代理查快取取回應 → 引擎裁定並記事件 → 終局輸出 log hash。

## 崩潰與競態
快取缺項即硬停（不得現場呼叫真模型補洞）；代理提出非法動作由引擎裁定拒絕並記 `rejected` 事件，不污染狀態。事件寫入經本地原子 outbox，外部存證以 log hash 查回，未知即停。

## 協定與停止上限
固定 tick 上限 1000；只有完整版本鍵相符且已有凍結回應時才命中；缺項就停止。可重現不變量：剔除一切非確定輸入，時間一律取自引擎 tick 而非系統時鐘。

## 測試
| fixture | 操作 | 可觀察預期 | AC |
|---|---|---|---|
| seed=42、滿快取、10 代理 | 連跑兩輪 | 兩輪 `events.jsonl` SHA-256 相同 | AC1 |
| 同基準只切換注入的假時鐘 100／200，讓交易數量隨之改變 | 重跑兩輪 | hash 相異，checker 報 `REPRODUCIBILITY_BROKEN` 並定位注入 | AC2 |
| 快取抽掉一項 | 跑模擬 | 硬停並報缺項鍵，不現場補模型 | 崩潰路徑 |
| tick 設 1000 上限 | 灌入不收斂劇本 | 停於 1000，輸出部分 log hash | 停止上限 |

### 分工是否真的出現

固定十個代理的起始庫存、需求、每回合行動額度與外部衝擊表；五人可採集、五人可加工，每人也能交易。引擎根據期初快照收集行動，按 (tick,agent_id,action_no) 結算並核對庫存非負及點數守恆。先用固定規則策略，再僅將兩人的決策替換為凍結的自主策略回應；策略位置配對交換，記錄各人的工作類別分布、需求履約數／到期需求數與無效行動。觀察不到改善也屬實驗結果。AC3 用十單到期需求的手算 fixture，七筆有效成交、三單缺貨，另重放一筆已結算成交：履約分子 7、分母 10；重放不增加履約或財富。

回應鍵固定為 SHA-256(canonical_JSON({sim_version, rules_version, model_id, model_config, view_digest, prompt_digest}))。同一 prompt 單獨更改 rules_version 或 view_digest，必須取不同鍵；fixture 只備原鍵時，兩種改動都應報缺項並停下。事件使用排序鍵、固定整數格式的 UTF-8 JSONL，排除真實時間與機器路徑；診斷清單另存首次不同的 tick、agent、決策來源。AC2 的兩個假時間必須走不同動作，避免真時計時碰巧相同造成假陰性。

## 接入任務隊列與 harness（整合待驗）

一份凍結情境的完整模擬是一件工作。鍵含實驗 run、情境、seed、規則與回應快取摘要；重複對照試驗另有自己的 run。harness 以本機確定性引擎執行，內部 tick、個別代理動作與交易排序均由引擎裁定。交回 events.jsonl 摘要及守恆／履約檢查；worker 身分、世代、真實時間與路徑放在收據外層。

驗收時凍結輸入，讓 A 中斷、B 從頭重跑，比對單 worker 基線的完整事件 hash，並檢查只有一份有效結果。抽去一筆快取必須停在可定位的缺項，實際模型呼叫數為零。

認領、產物提交、對帳與多機門檻見[共用執行契約](../../task-scheduler-lab/workflow-harness.md)。
