# M5k 試點核准案｜待 owner 決定，非執行指令

**決策**：把「這份包能否在兩台主機上執行」與「可以跨主機領單」分開核准。M5j 封存內 NodeGate 固定 bind 127.0.0.1 隨機 port、SmokeWorker 固定連 localhost；即使 ACL 放行，也不能拿它直接證明遠端 18443 可用。不要用臨時隧道繞過驗收。

## A：提請批准的短暫主機驗收
- 目的／範圍：在既有私有映射的 scheduler 與 remote-worker **各自獨立**驗證 Debian 候選包可啟動 JVM 並寫讀 SQLite。不做跨主機領單。owner 為批准人，本輪執行 agent 為執行與回滾負責人。
- 固定成品：來源 `fb471cfcf4e7b937095abfb5466c5f5e51653672`，封存 SHA-256 `183254676c9fde966f91ef82c1b543d5a550ddbb96ac0577db0870c0c99c7acd`。程序為本 PR 合併版 `host_smoke.py`，不接受從命令列覆寫 digest。
- 連線與權限：只透過既有、已核對的 SSH 入口傳包與腳本；私有暫存目錄、非 root 專用帳號、無 sudo。無適用帳號、空間不足、目標 stable ID 或 hash 不符即停，不擅自建立帳號。除 localhost 臨時測試埠外不新增監聽；不改 ACL、套件、systemd、GitHub 任務或模型設定。
- 窗口：收到明確核准後一次，兩台依序、每台最多 5 分鐘；第一台失敗則不做第二台。先核對 Python 3.12+、sha256sum、帳號和暫存空間。腳本校驗封存與逐檔摘要→用包內 Java 啟動 IdentityLab→以一次性 key 對全新測試庫寫讀一筆 ready 任務→結束程序、回收測試目錄。
- 成功／回滾：每台記 UTC 起訖、角色、核准連結、版本與 digest、退出碼、讀回結果；執行者確認沒有屬於本輪的殘留程序、監聽與資料後，刪除上傳的 archive/腳本。中斷時依專用目錄／程序身分查證清理，不廣泛 kill、不碰既有服務。無法查證列為待人工清理，不報成功。回報於 REVIEW.md 新事件及證據 PR。

## B：跨 VPS 領單（不在 A 的核准內）
只考慮 remote-worker → scheduler tailnet TCP/18443；權威端 SQLite 與控制 API 維持 loopback。仍缺有效 ACL 查核、與部署方式一致的服務端 bind／client 目的地、遠端證書 SAN／指紋、撤銷測試及對應的新候選 digest。須提出具體差異與獨立批准；不因 A 通過而自動開放。
