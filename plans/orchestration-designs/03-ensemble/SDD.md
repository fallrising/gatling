# 03-ensemble 設計文件

## 元件
- `generator`：對每案建立隔離上下文目錄 `ctx/P<i>/`，僅注入題目檔 `spec.md`。
- `anonymizer`：產生 `adjudication/input/P<i>.anon.md`，剝除模型名與路徑，並寫 `mapping.json`（僅存本機，不進裁決輸入）。
- `adjudicator`：讀全部匿名案與 `spec.md`，寫 `report.md` 與 `review-log.jsonl`。

## 權威
`spec.md` 為唯一需求權威；`review-log.jsonl` 為擇優理由的權威紀錄。裁決器只看匿名化輸出。

## 欄位與介面
提案紀錄：`{id, ctx_dir, marker, anon_path}`；評審紀錄：`{case, score, risks[], verdict}`。介面：`generate(spec, n)`、`anonymize(proposals[])`、`adjudicate(anon_dir, spec)`。

## 正常流程
generate 逐案隔離生成 → anonymize 剝識別 → adjudicate 交叉評審 → 寫報告。

## 崩潰與競態
某案生成失敗：其餘案照常評審，報告標記 `P<i>: MISSING`，不阻斷。anonymize 崩潰即中止，不讓未匿名資料進入裁決輸入。

## 協定與停止上限
N 上限 5；隔離不變量：`ctx/P1` 不得出現 `ctx/P2` 內容。外部效果（如報告匯出）僅經 outbox 本地原子記錄，匯出失敗即停止，不重試猜測。

## 測試
| fixture | 操作 | 可觀察預期 | AC |
|---|---|---|---|
| P1 輸入含 `ENS-MARKER-A`，N=3 | 跑完整管線 | `ctx/P2/**` 與 `adjudication/input/**` 皆 grep 不到標記 | AC1 |
| 同題目 N=3 合成提案 | 跑 adjudicate | 報告含三案風險條目，輸入僅見 P1..P3 | AC2 |
| 同基準但 P2 生成拋錯 | 重跑 | 報告標 `P2: MISSING`，其餘照常 | 崩潰路徑 |

### 盲評、擇優與整合

身份標記只放在私有測試中繼資料；匿名器剝掉來源標記並打亂公開案號，交叉評審只能讀匿名案文。每案兩位非作者依預存的相容性、失效行為及資源上限給分，每項 0–2，缺證據得 0；硬性相容測試失敗即淘汰。裁決器選總分最高合格案為基底；同分或不足兩案有效即待決。僅在整合後通過原驗收時才納入其他案的優點，否則保留選定基底。AC3 使用三份 fixture：最高總分者故意違反硬限制、次高者合格、第三者有一項可移植改進。預期選次高者、留下首案反例，且不採納導致回歸的改進。

固定三份合成提案、兩位評審、分數表與步數上限，比較同一候選集以單一評審或交叉評審裁決；另行評估多取樣的成本，禁止將二者收益混算。
