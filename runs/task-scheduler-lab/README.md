# 單機 claim / recovery 切片
Linux、Java 21、Xerial SQLite JDBC（含 native library）、Python 3。於本目錄執行：

```sh
classes=$(mktemp -d)
export CLASSPATH="$classes:/usr/share/java/sqlite-jdbc.jar"
javac -d "$classes" Lab.java && python3 test_lab.py
```

實測 OpenJDK 21、Xerial 3.46.1.3。測試建立暫存資料庫與 loopback 服務；兩個 OS 行程同步競領，初代不續租，二代接手。接著模擬效果已送出但本機未記錄成功，殺掉並重啟服務，查回同一份效果。另測失敗三次後進 dead。輸出 PASS，不代表 GitHub 或多機實測。

限制：識別碼代替真工作包，worker 是測試 client；loopback 無身分驗證，不能開放到其他主機。publish 目前橫跨替身呼叫持有寫交易，只用來驗證故障語義，不作為遠端發布架構。retry 尚無 jitter；無 history、人工重送、效能結論。SQLite busy 超時目前只會斷線。

下一次任務：沿用本分支與 PR，先將效果發布拆出 SQLite 寫交易，注入 complete 前後崩潰、busy 與收據矛盾；保持兩個行程競領及恢復測試通過，提交證據，不接 GitHub 或部署。
