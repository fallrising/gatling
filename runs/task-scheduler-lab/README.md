# 單機 claim / recovery 切片
Linux、Java 21、Xerial SQLite JDBC（含 native library）、Python 3。於本目錄執行：

```sh
classes=$(mktemp -d)
export CLASSPATH="$classes:/usr/share/java/sqlite-jdbc.jar"
javac -d "$classes" Lab.java && python3 test_lab.py
```

實測 OpenJDK 21、Xerial 3.46.1.3。測試建立暫存資料庫與 loopback 服務；兩個 OS 行程同步競領，初代不續租，二代接手。接著模擬效果已送出但本機未記錄成功，殺掉並重啟服務，查回同一份效果。另測失敗三次後進 dead。輸出 PASS，不代表 GitHub 或多機實測。

限制：識別碼代替真工作包，worker 是測試 client；loopback 無身分驗證，不能開放到其他主機。M2 將 publish 分為讀意圖、獨立提交替身效果、短交易確認；不跨服務持有 jobs 寫交易。替身支援唯一鍵，不能假設 GitHub 也支援。retry 尚無 jitter；無 history、人工重送、效能結論。領單遇 SQLITE_BUSY 回 BUSY，不耗 attempt。矛盾結果保留在 sink 並將任務隔離。新增 busy 與收據衝突注入，本機完整腳本通過。

下一次任務：沿用本分支與 PR，注入 complete 交易提交前後崩潰，以及發布端被阻塞時其他工作仍可領取；保持兩個行程競領及恢復測試通過，提交證據，不接 GitHub 或部署。
