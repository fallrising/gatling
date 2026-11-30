# M5b 雙 VPS 試點草案（未部署）

目的只驗證兩個不同身分的 dev worker 接手同一個假任務。無 GitHub 寫入、模型費用、真實 repo checkout 或現有 timer 變更。

|部署角色（不代表主機名稱）|角色及秘密分配|
|---|---|
|scheduler|唯一調度器與本機 SQLite、假交付端；本機測試 worker A 使用 DEV。control、reader 不分發到遠端。|
|remote-worker|測試 worker B 使用獨立 DEV_PEER，只允許其受控 tailnet 節點通往試點入口。|

上線前門檻：確認節點身分、名稱與 ACL，不用來源 IP 暱稱代替身分。設計且審查節點感知的代理：後端維持 loopback，遠端只接受指定節點的 worker 操作，不把 control、reader 或無認證 Lab 暴露出去。tailnet 到達權不等於應用授權；禁止記錄 bearer 與 lease。使用獨立帳號、私有目錄及全新資料庫。先以非准入節點及不相符的節點／憑證測拒絕。M5c 已用 loopback NodeGate 驗證 mTLS worker 憑證指紋與 bearer 的固定配對；這是持有節點私鑰的證據，不是 Tailscale 節點證明。真實 ACL、憑證配發／撤銷與主機隔離未驗證。服務端與代理僅限試點專用主機的可信本機程序，不防本機旁路。

驗收：A 領取後停止續租；B 在有效期內無法操作 A 的租約，過期與退避後取得下一世代。恢復 A 的連線，不能覆寫 B。只允許一個成功終態與替身收據。保留去識別的世代、owner、狀態與 CI／人工查核紀錄，不複製密鑰。權威服務失聯時兩台停止領新單。

輪替：暫停入列、排空或等租約逾期，替換指定 worker 的私有環境憑證並重啟服務及該 worker；驗證舊 key 被拒、新 key 仍是原 principal。這不是熱輪替。若節點疑似失陷先撤銷連線與憑證，不回復舊 key。

停止／回滾：停止兩個假 worker 與專用入口、撤銷臨時 ACL 和秘密，保留唯讀試點資料與收據。不要還原舊資料庫繼續執行，以免世代倒退。任一錯誤放行、重複效果、無法撤銷或干擾現有工作即停止。

本機重跑：沿用 README 的編譯環境，編譯 Lab.java、IdentityLab.java 與 NodeGate.java，執行 `python3 test_node.py`，需 openssl 與 keytool。測試在暫存目錄產生一次性憑證。

M5d 容量契約：兩個活動 handler（含握手），滿額立即關閉新連線，不轉送、不耗任務 attempt。五秒內未完成准入不轉送，另有整體 handler 的十二秒中斷計時器。不是每節點公平保留，也不限制 OS backlog。客戶端不可把連線錯誤直接解讀為工作未提交；查證任務狀態後再決定是否重試。

待核准的秘密生命週期：各 worker 的私鑰在該 VPS 產生，只送 CSR；核對節點與 CSR 後簽發短效 worker cert，經獨立通道核對 SHA-256 指紋；bearer 分開配發，檔案僅服務帳號可讀。撤銷時先封閉入口並終止既有連線，移除／替換 pin 與 bearer，重啟入口及對應後端，驗證舊組合被拒才重新開放。現版兩個 pin 皆必填，無安全替代綁定時保持停機。

提案 ACL 僅增加 remote-worker → scheduler 指定試點 TCP port，不能容許後端、SSH 或其他目的地。這是需求而非已審核的實際差異；需先讀現有 grants/ACL，含既有廣域允許，核對最終有效權限。M5e 本機唯讀實查：`tailscale status --json | python3 pilot_preflight.py` 得 daemon_running=true、兩角色 not_visible、effective_acl=not_verified、deployment=blocked，退出 2。這只代表從本機視角沒有候選角色的確切主機名或 DNS 首段；不是兩台離線的證據。系統名稱解析也未找到這兩個別名。檢視 kernel 相關路徑僅找到工具與舊安裝筆記，未取得權威 ACL 快照；無法宣稱需新增規則或現有規則已足夠。

M5f：hzv 不屬於這次試點。部署角色與主機別名分離；私有 JSON 的鍵為 scheduler、remote-worker，舊鍵直接拒收而非猜測遷移。下次任務：以私有映射核對有效 ACL 與部署範圍。用 `tailscale status --json | python3 pilot_preflight.py --bindings /private/path/bindings.json` 重查。退出 0 只表示節點唯一且在線，仍不准部署。另需現行政策唯讀來源或管理者核對實際端點、port、允許／拒絕矩陣的證據，才能產生 ACL 差異及具體核准案。不要將原始 inventory、node ID、密鑰或政策全文貼進公開 PR。批准時須列實際節點、入口、ACL 差異、測試窗口、回滾負責人與證據回報位置。
