# M5b 雙 VPS 試點草案（未部署）

目的只驗證兩個不同身分的 dev worker 接手同一個假任務。無 GitHub 寫入、模型費用、真實 repo checkout 或現有 timer 變更。

|候選節點（待 owner 確認）|角色及秘密分配|
|---|---|
|hzv|唯一調度器與本機 SQLite、假交付端；本機測試 worker A 使用 DEV。control、reader 不分發到遠端。|
|de-1|測試 worker B 使用獨立 DEV_PEER，只允許其受控 tailnet 節點通往試點入口。|

上線前門檻：確認節點身分、名稱與 ACL，不用來源 IP 暱稱代替身分。設計且審查節點感知的代理：後端維持 loopback，遠端只接受指定節點的 worker 操作，不把 control、reader 或無認證 Lab 暴露出去。tailnet 到達權不等於應用授權；禁止記錄 bearer 與 lease。使用獨立帳號、私有目錄及全新資料庫。先以非准入節點及不相符的節點／憑證測拒絕。M5c 已用 loopback NodeGate 驗證 mTLS worker 憑證指紋與 bearer 的固定配對；這是持有節點私鑰的證據，不是 Tailscale 節點證明。真實 ACL、憑證配發／撤銷與主機隔離未驗證。服務端與代理僅限試點專用主機的可信本機程序，不防本機旁路。

驗收：A 領取後停止續租；B 在有效期內無法操作 A 的租約，過期與退避後取得下一世代。恢復 A 的連線，不能覆寫 B。只允許一個成功終態與替身收據。保留去識別的世代、owner、狀態與 CI／人工查核紀錄，不複製密鑰。權威服務失聯時兩台停止領新單。

輪替：暫停入列、排空或等租約逾期，替換指定 worker 的私有環境憑證並重啟服務及該 worker；驗證舊 key 被拒、新 key 仍是原 principal。這不是熱輪替。若節點疑似失陷先撤銷連線與憑證，不回復舊 key。

停止／回滾：停止兩個假 worker 與專用入口、撤銷臨時 ACL 和秘密，保留唯讀試點資料與收據。不要還原舊資料庫繼續執行，以免世代倒退。任一錯誤放行、重複效果、無法撤銷或干擾現有工作即停止。

本機重跑：沿用 README 的編譯環境，編譯 Lab.java、IdentityLab.java 與 NodeGate.java，執行 `python3 test_node.py`，需 openssl 與 keytool。測試在暫存目錄產生一次性憑證。

下次任務：凍結試點入口設計與容量限制、確認節點私鑰配發與撤銷、核對真實 ACL 差異，再提部署批准。批准時須列實際節點、入口、ACL 差異、測試窗口、回滾負責人與證據回報位置。
