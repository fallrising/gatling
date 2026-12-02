# 十代理點數經濟使用手冊

用同一批十張訂單比較策略換位後的履約數，並檢查每筆成交是否能從事件日誌重現。每個席位讀到該回合開始時的視圖，行動取自隨附的凍結回應。整個示範可離線執行。

## 跑一組可重現的對照

從 Gatling 根目錄執行。使用 Linux、Python 3.11 以上與標準函式庫。父目錄可先建立，傳給 `run` 的輸出目錄必須是新路徑。

```sh
lab=plans/orchestration-designs/10-agent-simulation
work=$(mktemp -d)
python3 -B "$lab/experiment.py" run "$work/economy"
python3 -B - "$work/economy/comparison.json" <<'PY'
import json, sys

with open(sys.argv[1]) as f:
    data = json.load(f)
print("AC1", data["ac1"]["status"])
print("AC2", data["ac2"]["status"], data["ac2"]["first_difference"][0])
print("AC3", data["ac3"]["fulfilled"], "/", data["ac3"]["due"])
PY
```

`run` 以種子 42 跑三組各兩回合。基準組十人依固定規則；配對組只替換席位 0 和 5 的策略；換位組再將這兩個策略互換。依序應印出 **5/10、6/10、5/10**。這三個分數是這份合成情境的到期訂單履約數。

| 檢查 | 應看到的結果 | 如何判讀 |
| --- | --- | --- |
| AC1 | `MATCH` | 基準組與重跑的事件檔 SHA-256 相同。 |
| AC2 | `REPRODUCIBILITY_BROKEN`，首個差異出現在第 2 回合、代理 0 | 刻意讓同一決策讀取 100、200 兩個假時鐘；找得到差異才通過檢查。 |
| AC3 | 獨立手算組 `7 / 10` | 七筆有效成交、三筆缺貨；重送同筆成交不增加履約或財富。 |

## 資料流

回合以凍結的輸入與回應推進。能否重現由提交過的事件序列及其摘要判定。[資料流圖](DATA-FLOW.md)

`baseline/events.jsonl` 記錄正式結算順序。`baseline/sources.jsonl` 同一行記錄決策來源，可用來追 AC2 的第一個差異。每個輸出組有自己的資料庫及寫入鎖。[結算引擎](simulation.py) · [事件落盤與查回](journal.py)

## 中斷後核對

```sh
python3 -B "$lab/experiment.py" recover "$work/economy/baseline"
python3 -B -m unittest discover -s "$lab"
```

`recover` 會從已提交的完整回合補齊兩份 JSONL，再印出事件摘要。本次基準值為 `c555043539d0f06a6f8cb6a7c19f5ced75be69402166d4f4b687275bf24463af`。恢復可補日誌，若要重算之後的回合，請用新目錄重跑。若檔案已與 outbox 衝突，保留原目錄供查核；缺少凍結回應時，記下缺項鍵並核對規則、視圖與快取版本。

11 項專測涵蓋截斷輸出復原、假時鐘、點數守恆、快取缺項與回合上限。實驗只支持這批固定策略的比較；真模型品質和跨 worker 交接另有驗收條件。[固定比較紀錄](../../../runs/10-agent-simulation/comparison.json) · [整合設計](SDD.md)

## 業務邏輯與程式審查

- **Claude Code Opus 5.5** 核對十單手算案例中七單履約、三單缺貨，重播交易收據不改餘額。`Engine.run` 的假時鐘試驗利用已標記的來源定位差異；未插入來源標記的外部時間依賴無法由此自動定位。
- **agy Neon** 同樣指出來源追蹤的範圍，並核對回合上限。我們以等待策略分別要求 999、1,000、1,001 回合，得到 999／COMPLETED、1,000／TICK_LIMIT、1,000／TICK_LIMIT。最後兩次共用同一終態；要判斷是否真的截斷，應將原始要求與實際回合數一起讀取。

本節核對的程式版本為 [6688cd6](https://github.com/fallrising/gatling/tree/6688cd6cc8b9fee2f1eef0f237fda18d82e6c039/plans/orchestration-designs/10-agent-simulation)。
