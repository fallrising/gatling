# Gatling Java 21 調度實驗

先看 [M6：一份提案到一份可下載產品收據](PROPOSAL.md)、[任務看板](TASKS.md)、[產品決策與部署帳本](REVIEW.md)。

## 基礎單機 claim / recovery 切片
Linux、Java 21、Xerial SQLite JDBC（含 native library）、Python 3。於本目錄執行：

```sh
classes=$(mktemp -d)
export CLASSPATH="$classes:/usr/share/java/sqlite-jdbc.jar"
javac -d "$classes" Lab.java FaultLab.java && python3 test_lab.py && python3 test_windows.py
```

實測 OpenJDK 21、Xerial 3.46.1.3。測試建立暫存資料庫與 loopback 服務；兩個 OS 行程同步競領，初代不續租，二代接手。接著模擬效果已送出但本機未記錄成功，殺掉並重啟服務，查回同一份效果。另測失敗三次後進 dead。輸出 PASS，不代表 GitHub 或多機實測。

限制：識別碼代替真工作包，worker 是測試 client；loopback 無身分驗證，不能開放到其他主機。M2 將 publish 分為讀意圖、獨立提交替身效果、短交易確認；不跨服務持有 jobs 寫交易。替身支援唯一鍵，不能假設 GitHub 也支援。retry 尚無 jitter；無 history、人工重送、效能結論。領單遇 SQLITE_BUSY 回 BUSY，不耗 attempt。矛盾結果保留在 sink 並將任務隔離。新增 busy 與收據衝突注入，本機完整腳本通過。

M3：完成以交易提交為界，不以 client 是否收到回應判定。FaultLab 在指定點通知測試並等待，不接受 socket 選擇故障點。父行程於更新 job、未寫 outbox 時以及提交後回應前分別殺掉 JVM；前者恢復 running/0 意圖，後者 publishing/1 意圖，重啟各得一份收據。另一案例暫停在呼叫 sink 的邊界，未放行前另一任務成功入列並領取。僅驗單機程序故障，不是斷電或真實網路測試。

下一次任務：在單機假服務新增工作狀態與嘗試歷史的唯讀查詢，驗證舊世代被拒與死信可追溯，不在回應中暴露 lease token；人審後再考慮多機。
