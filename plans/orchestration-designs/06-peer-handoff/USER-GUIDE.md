# 06 · 判斷同儕交接是否已生效

alpha 原本負責 `/v2/users`。兩個本機節點各自投票後恢復傳輸，beta 可能收到亂序或重複的訊息。要判定誰可以接手，查看最後的 holder 與證書摘要。測試中的節點、網路和身分都是本機替身，不需要執行 agent 或啟用網路。

## 重播同意與分票

從 Gatling 根目錄使用 Python 3.11 以上、SQLite 標準模組與 POSIX shell。命令會在一個新目錄共建四組情境的資料庫（兩條路徑 × 兩種投票情境）。

```sh
lab=runs/06-peer-handoff
work=$(mktemp -d)
python3 -B "$lab/replay.py" "$work"
cmp "$work/comparison.json" "$lab/evidence/comparison.json"
cmp "$work/direct/agreement/handoff.md" "$lab/evidence/handoff.md"
cat "$work/direct/agreement/handoff.md"
python3 - "$work/comparison.json" <<'PY'
import json, sys
with open(sys.argv[1]) as stream:
    cases = json.load(stream)["direct"]["cases"]
for name, case in cases.items():
    state = case["state"]
    print(name, state["status"], state["holder"], state["reason"])
PY
python3 -B -m unittest discover -s "$lab" -v
```

同意時應看到 `agreement effective beta None`，交接文件包含 `users-v2.1`、提案與證書的 SHA-256，以及兩方投票收據。分票時應看到 `split undecided alpha split votes`。兩個 `cmp` 以 0 退出表示整份比較及有效證書可重現。兩種路徑各測同意、分票兩題，中介轉送共 8 次，直接轉送 0 次；每跳 1 ms 來自固定測試時鐘。

## 資料怎樣流動

兩端收件紀錄分別去重與排序。雙方確認同一版本才能產生交接證書。[資料流圖](DATA-FLOW.md)

## 遇到未決怎麼查

先讀 `comparison.json` 對應情境的 `state` 與 `arrivals`。每題實際投遞順序為 alpha 2、alpha 1、alpha 1、beta 1；收到第一封或收到一次重傳，都不足以啟用新 holder。若回應遺失，使用實作 API 的 `Experiment.reconcile()` 查原 sender 與 seq 的收據，查無收據會保留待確認狀態。分票時由 owner 決定是否結束 epoch 再開新一輪。保留情境目錄內的 `alpha.sqlite`、`beta.sqlite` 與 `register.sqlite`，重跑比較請改用新的空目錄。

本例以單一 register 條件更新 holder。真實斷網、跨機身分認證及證書生效後派發開發工作仍待整合。[實作與恢復 API](../../../runs/06-peer-handoff/README.md) · [已提交的交接證書](../../../runs/06-peer-handoff/evidence/handoff.md)

## 業務邏輯與程式審查

- **Claude Code Opus 5.5** 核對分票不能轉移 holder，並指出 `deliver` 送出後若收據持續未知，`reconcile` 只查同一鍵。延遲訊息實際到達後可查回；永久遺失時只會留待核對或截止，操作員不能把未知當成成功。
- **agy Neon** 核對 `Peer.recv` 依 sender 與 seq 去重、`finalize` 需雙方確認同一版。模型另質疑交易中的資料庫掛載；在受測 SQLite 3.45.1 上，從 `Experiment.send` 成功送出第一則訊息，18 項專測也通過。這份證據適用於雙節點與本機共用登記庫。

本節核對的程式版本為 [6688cd6](https://github.com/fallrising/gatling/tree/6688cd6cc8b9fee2f1eef0f237fda18d82e6c039/runs/06-peer-handoff)。
