# 06 · 同儕契約交接

兩個本機節點協商 `/v2/users` 的工作版本，起始 holder 是 alpha。產品需求與四組驗收操作見 [PRD](../../plans/orchestration-designs/06-peer-handoff/PRD.md) 和 [SDD](../../plans/orchestration-designs/06-peer-handoff/SDD.md)。

從 repo 根目錄執行以下命令。Python 3 標準函式庫即可重跑，輸出位置須為新建或空目錄。

```sh
python3 -B -m unittest discover -s runs/06-peer-handoff -v
output=$(mktemp -d)
python3 -B runs/06-peer-handoff/replay.py "$output"
cmp "$output/comparison.json" runs/06-peer-handoff/evidence/comparison.json
cmp "$output/direct/agreement/handoff.md" runs/06-peer-handoff/evidence/handoff.md
```

## 結果

| 每組各跑相同的兩題 | 中介者轉送次數 | 單則到達時間（模型） | 生效 | 未決 |
| --- | ---: | ---: | ---: | ---: |
| 逐則經中介者 | 8 | 2 ms | 1 | 1 |
| 直接送給同儕 | 0 | 1 ms | 1 | 1 |

每題雙方先在本機投票，再恢復傳輸。固定投遞順序為 alpha 2、alpha 1、alpha 1、beta 1。第一題投給同版，第二題投給不同版。兩條路徑收到相同的訊息內容、次序與收據；同版時產生逐位元相同的 [handoff.md](evidence/handoff.md)，分票時仍由 alpha 持有。每經一跳，測試時鐘前進 1 ms。實際網路延遲與真實服務的可靠性仍待量測。各次投遞的摘要、出發／到達時間和最後狀態見 [comparison.json](evidence/comparison.json)。

## 儲存與復原

- `alpha.sqlite` 與 `beta.sqlite` 各自保存 outbox、inbox、連續游標、已套用版本、隔離內容與票據。每個 sender 在整個資料庫使用同一組序號，從 1 開始，跨 epoch 繼續編號。相同鍵的合法重送讀回原結果；異內容進隔離，保留先前持久化的內容。補齊缺號時在單一交易按序套用。
- 本機投票與 vote_ack 寄件意圖一同提交。每位成員每個 topic、epoch 只投一版；普通訊息的送達收據可用來補查遺失回應。重新開啟同一個目錄後用 `Experiment.reconcile()` 查原鍵；收件端仍查無紀錄時暫停，可用 `summary()` 查待確認的 sender 與 seq。
- `register.sqlite` 保存本機試驗的預算、歷次 epoch、固定成員、證書和當前 holder。節點用各自持久化的兩份票據重建證書。原 holder 以條件更新啟用接手人，並在同一交易保存證書。任何讀者都可用 `handoff(epoch)` 從生效紀錄重建交接文件。角色是測試程式提供的可信身分。
- 控制器對每題最多接受 32 個不同寄件意圖、最多投遞 32 次（含重送）。自開題起滿 30 秒或用完投遞額度就停止後續工作，可從 `summary()` 取得 holder、各方票向及未決原因。只有 owner 能結束分票的 epoch 並開啟下一輪，歷史票據、題目已用時間和訊息數一併保留。

期限以每題為單位。首次觀察到滿 30 秒會將停止原因落盤。若讀票或保存寄件意圖時跨過期限，該次交易回滾，重開資料庫或時鐘回撥後仍可查回逾時摘要。期限前已生效的交接仍可用同一證書查回。這些邊界情境由 [期限回歸測試](test_deadline.py) 獨立驗證。
