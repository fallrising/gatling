# M5h：可搬移的單機執行包（未部署）

從此目錄執行 `JAVA_HOME=/path/to/jdk21 bash build-runtime.sh /absolute/new/pilot`。僅供 Linux x86_64；不下載依賴。輸入為本機 JDK 21 jmods、系統 Xerial SQLite JDBC/JNI（可用 JAR_DIR 與 SQLITE_JNI 覆寫），若有則納入 SLF4J API/NOP。BUILD.txt 記錄來源 commit、JVM 與原生函式庫依賴。不同工具鏈、時間及依賴可能產生不同 digest；不保證可逐位重現。

輸出 pilot/、pilot.tar.gz 與 pilot.tar.gz.sha256。從可信管道比對核准 digest 再解壓至新目錄，執行 `sha256sum -c SHA256SUMS --quiet`。checksum 不是簽章。CI 與本機均從解壓後的包以 PILOT_BUNDLE 指向目錄執行 `python3 test_node.py`；Python、openssl、keytool 只用於建立驗收環境。launch 用包內 Java/JNI 啟動 IdentityLab、NodeGate 與 SmokeWorker，服務 PATH 無 java，測試 worker 只接受 dev:runtime-smoke、一次 claim/done、不重試；控制端另行 publish 並回讀 succeeded。無密鑰入包。

這不是靜態連結或跨發行版承諾。目標仍須相容的 glibc、libsqlite3 等動態函式庫；兩個 VPS 尚未驗證。SmokeWorker 故意只連 localhost。測試包未上傳或交付主機，不包含服務安裝、憑證或 ACL 變更。清理時刪除專用輸出、封存檔及 checksum，不涉及系統 JDK。

M5i：建置時以 readelf 從包內 ELF 產生 ABI.json（受 SHA256SUMS 保護），探測端以本機 ldconfig 快取和 SQLite 動態符號查核，不執行外來 ELF。唯讀 SSH 實查兩台都是 Debian 13 x86_64、glibc 2.41；系統 SQLite 套件同為 3.46.1-7 系列但修訂版不同。M5h 的 Debian 本機包需求為 glibc >= 2.38、7 個外部 SONAME、78 個 sqlite3 符號，兩台均符合。此結果僅適用該受測包，不能替代實際 JVM 啟動、完整符號版本、核心／CPU 特性或 mTLS 領單驗收；CI 重建自己的包，獨立產生需求。

建置決策：這兩台試點以 Debian 13 x86_64 為基準，不把 Ubuntu CI 產物直接當作同一受測包。下一輪先固定輸入套件版本、校驗與授權文件；在不依賴系統 Java 的乾淨環境重新驗收。有效 ACL 和部署批准仍是獨立門檻，未向 VPS 傳送或啟動 JVM。
