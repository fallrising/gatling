# 08 · 檢查多工位批次的預算、部分完成與衝突

給要一起升級多個合成套件的操作者。輸入是八個葉任務及相依關係。單一 Python 程序用最多三個執行緒跑固定工作，再由一個整合者檢查所有候選。每件預留六個合成工作單位。這個計數可強制執行，真實模型的 token、費用及跨主機併發需要另測。

## 先看全數完成，再看預算用盡

從 Gatling 根目錄執行。需 Linux 或 macOS、Python 3.9 以上與 POSIX shell。每組使用尚未存在的輸出子目錄。

```sh
lab=plans/orchestration-designs/08-swarm
work=$(mktemp -d)
python3 -B "$lab/swarm.py" "$work/full" --tasks "$lab/tasks.jsonl"
python3 -B "$lab/swarm.py" "$work/low" --tasks "$lab/tasks.jsonl" --budget 10
python3 - "$work" <<'PY'
import json, sys
from pathlib import Path
for name in ("full", "low"):
    root = Path(sys.argv[1]) / name
    report = json.loads((root / "results/integration-report.json").read_text())
    print(name, report["status"], [r["task_id"] for r in report["done"]],
          "pending", report["pending"], "used", report["budget"]["used"])
PY
```

完整組應列出 t1 到 t8、`complete`、48 單位耗用。10 單位組只完成 t1，花了 6 單位；餘額不足以預留下一件，退出碼仍為 0。判斷整批是否完成請讀報告的 `status`、`done` 和 `pending`。`acceptance.json` 初始為空物件，留給人工簽核。

## 資料怎樣流動

葉任務留下候選，整合者核對路徑與全局結果後才記錄提交。預算不足時報告仍須保留未完成清單。[資料流圖](DATA-FLOW.md)

## 重現衝突與續行

```sh
python3 -B "$lab/swarm.py" "$work/conflict" --conflict
cat "$work/conflict/results/integration-report.json"
python3 -B "$lab/swarm.py" "$work/full" --resume-integration
python3 -B -m unittest discover -s "$lab" -v
```

第一行預期退出 1。t1、t5 的候選各自通過局部檢查，但兩者要求不同的 `shared/interface.json` 版本。報告應為 `conflict`、`done` 空白，`conflicts` 列出受影響路徑與消費者。比較兩份 `candidates/<task_id>/patch.json` 後才能決定如何改規格。修正工作輸入時請另開輸出目錄。

續行命令只重做既有 `pool.json` 之後的整合；完整組應再次回傳 `complete`。若回執不明，讀 `unknown_submit_id` 並對照 `outbox/` 與 `results/` 同名檔。候選缺檔或損毀則查 `candidate_errors`，還原原候選並確認服務回執後才續行。整合採本機檔案與回執替身，共用 scheduler 的租約和異機恢復另列在 SDD。[實作入口](swarm.py) · [恢復驗證](../../../runs/08-swarm-recovery/run.json)

## 業務邏輯與程式審查

- **Claude Code Opus 5.5** 核對三工位上限、每件預留六單位及獨立的接受欄。以 5 單位啟動時，沒有葉任務能開工，報告為 partial，完成清單為空。這與 10 單位可完成一件的手冊案例相符。
- **agy Neon 與 Opus** 都提醒 `_integrate` 會在衝突時寫出 `results/assembled.json`。我們重跑共用路徑衝突，得到退出碼 1、global_fixture=false、零提交與零 outbox。該檔此時是供診斷的候選快照；查驗交付時必須看 `integration-report.json` 與逐項提交收據。另測遺失一份收據後續行，報告保留七件 done、一件待查。

本節核對的程式版本為 [6688cd6](https://github.com/fallrising/gatling/tree/6688cd6cc8b9fee2f1eef0f237fda18d82e6c039/plans/orchestration-designs/08-swarm)。
