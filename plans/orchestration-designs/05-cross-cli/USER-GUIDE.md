# 05 · 用另一個 CLI 接手改名任務

用這個本機實驗驗證第二個工具拿不到第一個工具的對話，能否只靠交接包改對同一版程式。兩個執行器都是專案附的 Python CLI。適合檢查輸入輸出、改名結果和失敗停線；真模型品質、跨機調度及權限隔離另需實測。

## 跑一次比對

在 Gatling 根目錄以 POSIX shell 和 Python 3.10 以上執行。只需標準函式庫。兩次執行都用同一份輸入，把合成檔案 `counter.py` 中的 `count` 改為 `total`。每個輸出子目錄必須尚未存在。

```sh
lab=runs/05-cross-cli
work=$(mktemp -d)
python3 -B "$lab/supervisor.py" --arm baseline --out "$work/baseline"
python3 -B "$lab/supervisor.py" --arm trial --out "$work/trial"
diff -r "$work/baseline/handoff" "$work/trial/handoff"
diff "$work/baseline/apply/counter.py" "$work/trial/apply/counter.py"
cat "$work/trial/apply/counter.py"
```

兩行摘要都應為 `status: success`、`completed_steps: 2`。兩個 `diff` 都應安靜退出且狀態碼為 0。最後的函式應為 `increment(total)`，回傳 `total + 1`。交接包使用的原始檔與改好後的結果分別在 `handoff/`、`apply/`。

## 資料怎樣流動

用同一份交接包比較兩個第二步執行器。流程是否停線可從主管終態與每步原始輸出回查。[資料流圖](DATA-FLOW.md)

## 確認錯誤有停下來

在同一個 shell 裡注入第一步 stdout 截斷且 exit 為 1 的 fixture。

```sh
printf '%s\n' '{"fixture":"partial"}' > "$work/partial.json"
python3 -B "$lab/supervisor.py" --task "$work/partial.json" --out "$work/failed"
cat "$work/failed/supervisor_state.json"
cat "$work/failed/run_log.ndjson"
python3 -B -m unittest discover -s "$lab" -v
```

這次 supervisor 應以 1 退出。狀態檔顯示 `blocked`、完成步數為 0；日誌第一筆保存 planner 的 stderr 與不完整 stdout，第二步沒有啟動。先看日誌的 `normalized.status`、`stderr_raw` 與 `reason`，修正輸入後用**新的**輸出目錄重跑。若原因是外部效果未知，應先向效果來源查回原收據。這個 CLI 提供從頭重跑，沒有接續半完成目錄的指令。[實作與輸出格式](../../../runs/05-cross-cli/README.md) · [調度整合設計](SDD.md)

## 業務邏輯與程式審查

- **Claude Code Opus 5.5** 核對 `normalize` 會保留失敗的退出碼與 stderr，半截 JSON 會停線。兩個第二步執行器共用同一個 `handoff.apply` 解析器；這次比對能驗證冷接手，不能推論另一家 CLI 一定相容。帶 effect key 的工作要先查到確認收據才可跨步。
- **agy Neon** 指出空計畫的假成功。我們把替換 adapter 的輸入設為 `{"plan":[]}`，正規化、交接與 apply 全部回報成功，輸出檔案卻逐位元相同。內建改名 fixture 會產生一項修改；接其他 adapter 時，應核對實際差異與預期產物。另外，副檔名為 .yaml 的 adapter 設定只支援 JSON 子集。

本節核對的程式版本為 [6688cd6](https://github.com/fallrising/gatling/tree/6688cd6cc8b9fee2f1eef0f237fda18d82e6c039/runs/05-cross-cli)。
