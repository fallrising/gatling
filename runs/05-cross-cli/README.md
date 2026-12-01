# 05-cross-cli 離線實驗

比較兩條兩步流程。第一步固定由 planner 產生改名計畫。第二步在新目錄啟動新程序，基線用 planner 的 `apply` 指令，試驗組用不支援 resume 的 refactor 的 `--handoff` 選項。兩組都把合成的 `counter.py` 中的變數從 `count` 改成 `total`。這輪觀察的是交接、錯誤語意與停止條件。真實 CLI 品質、授權及成本仍待實測。

從 repo 根目錄執行，需 POSIX 與 Python 3.10+，只用標準函式庫。兩次 `--out` 各指定一個新目錄，以免覆蓋證據。

```sh
python3 -B runs/05-cross-cli/supervisor.py --arm baseline --out /tmp/cross-cli-a
python3 -B runs/05-cross-cli/supervisor.py --arm trial --out /tmp/cross-cli-b
diff -r /tmp/cross-cli-a/handoff /tmp/cross-cli-b/handoff
diff /tmp/cross-cli-a/apply/counter.py /tmp/cross-cli-b/apply/counter.py
python3 -B -m unittest discover -s runs/05-cross-cli -v
```

| 檔案 | 查驗方式 |
| --- | --- |
| `orchestrator.json` | 管理步序、CLI 與版本、步數、時間及輸出預算。基線只覆寫第二步 CLI ID。 |
| `adapters/*.yaml` | 以 CLI 及版本登記輸入、命令、輸出格式、resume 與取消方式。檔案使用 YAML 的 JSON 子集，直接以標準函式庫讀取。 |
| `handoff/handoff.json` | 兩組共用 task、attempt、設計基準 SHA、規格版本、可寫路徑、未決問題及必要產物摘要。`plan.json` 只含第一步正規化 payload。`counter.py` 為固定的合成來源。兩檔各有 SHA-256。 |
| `run_log.ndjson` | 每次執行記錄版本探針、程序實際返回碼，以及符合 `schema/cli_result.v1.json` 的 `normalized`。非零 exit 優先判 error，解析細節與 stderr 原文可直接查回。 |
| `supervisor_state.json` | 顯示目前步驟、已完成步數及 blocked 原因。只有兩步都完成時 CLI 才以 0 結束。 |
| `effects.json` | 本機查回替身。以 effect_key 查到 `confirmed` 才可跨步。測試在兩次 `invoke` 之間移除既有紀錄，驗證主管在建立第二步工作目錄前停止。 |

每步共用 5 秒和 stdout、stderr 各 64 KiB，含版本探針。超時記 124，超量記 125，保留上限內的原文及停止原因。主管先在新工作目錄查詢 CLI 版本，再把第一步記下的接手包 SHA-256 傳給第二步。接手 CLI 逐一核對實際讀入的 manifest 和產物，再套用改名並檢查 Python 語法。缺檔時，日誌保留該 CLI 的版本、exit 與 stderr，主管狀態指出檔名。

自動測試用 `Supervisor.invoke(step_id)` 注入步間故障，以 `aggregate()`、實際產物與日誌交叉驗證。可回讀的兩組成功紀錄及 AC1 故障紀錄存於 [evidence](evidence/)。

本輪從正常入口重跑基線、試驗組與半截 JSON 故障。三份執行日誌各自與首輪逐位元相同。新增的三個反例分別檢查含 NaN 的 stdout、以 Python 保留字作為改名目標、以及接手前缺少來源檔時的診斷。兩組產物摘要與反例結果見 [複驗紀錄](evidence/verification.json)。
