# M5g｜指定連接埠的部署前檢查

候選入口為 scheduler 的 tailnet IPv4 TCP/18443，後端仍限 loopback。用私有映射核對兩台 Self.ID，在 scheduler 以 `ss -H -ltn 'sport = :18443'` 查無監聽；在 remote-worker 執行 `python3 port_precheck.py VERIFIED_SCHEDULER_TAILNET_IP`（可走 SSH stdin，不寫入檔案）。僅嘗試一次 TCP 連線，不送 payload。實測 refused，並非有效 ACL 判定；即使 connected 也可能是其他服務，不可自動派工。端口是否閒置要在啟動時重查。

兩台的非互動 SSH PATH 都未找到 java；不表示其他路徑、容器中一定沒有 JDK。權威 ACL 或管理者驗證證據仍未取得。本輪未安裝、未監聽、未更改政策。

## 下次任務
先在本機準備可驗證的 Java 21／JDBC 發行包與 mTLS worker client，使用隔離的兩個程序驗證不依賴系統 Java 或公開服務；提出包來源、校驗值、目標架構和清理清單。部署核准須明列 scheduler 與 remote-worker、專用帳號、批准的執行包、僅限 tailnet 的 18443、最小 ACL 差異、試點窗口與停止方式。若無法取得現行政策或需廣域放行，不開始部署。
