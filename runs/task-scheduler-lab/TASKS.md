# 任務看板：Java 21 調度實驗

|里程碑|狀態／證據|交付與邊界|
|---|---|---|
|M1 單機隊列|完成，PR #72|雙行程領取、租約換代、舊結果拒絕、退避與死信|
|M2 發布與補償|完成，PR #72|發布不持有隊列寫交易；遺失回應查回收據；矛盾隔離|
|M3 崩潰窗口|完成，PR #75|完成交易前後殺 JVM；發布暫停不妨礙新任務|
|M4 唯讀任務歷史|本輪實作與驗收|`history TASK [AFTER_SEQ]`：狀態、世代、領取者、失效／拒絕及死因，最多 50 事件，不回傳租約 token|
|M5a 單機身分|已實作並本機驗證|IdentityLab 專用入口：control 入列／發布、reader 查歷史、dev 與 verify 各領固定工種；冒用對方租約被拒。|
|M5b 本機接手預演|已實作並本機驗證|兩個不同身分同領 dev 工種，租約不可交換；過期接手與重啟換 key。|
|M5c 本機入口綁定|本機驗證|NodeGate：mTLS peer 憑證指紋須和 worker bearer 匹配；不轉送控制與查詢。|
|M5d 入口容量|已實作並本機驗證|兩個活動 handler；超額不碰隊列、閒置槽回收後恢復領取。|
|M5e 試點預檢|工具完成；部署阻塞|本機未比對到兩個節點，現行 ACL 未核實；需私有節點映射及政策證據。|
|M5f 角色更正|映射已核對|兩台 SSH Self ID 對應不同角色且在線；worker → scheduler 的 tailnet ping 成功。指定 TCP port 的政策尚未驗證。|
|M5g 指定 port 預檢|完成，未部署|[TCP/18443 無監聽、連線 refused，兩台 SSH PATH 無 java；交接與核准門檻](PORT.md)|
|M5h Java 執行包|本機驗收完成|[驗證封存檔、解壓後無系統 Java 完成 mTLS 假任務](RUNTIME.md)|
|M5i 原生 ABI 預檢|兩台靜態核對完成|Debian 13 x86_64；受測包需求均可見，尚未遠端執行。|
|M5j 輸入鎖定與候選包|本機驗收；未部署|[產品決策、失敗／修正、成品 digest 與部署帳本](REVIEW.md)|
|M5k 主機驗收核准案|本機程序驗證；等待 owner|[A 兩台各自驗收，B 跨機另批](APPROVAL.md)|
|M5l A 階段第一次窗口|已批准；第一站前置檢查阻塞|穩定 ID、hash 符合；未確認指定帳號，未上傳。待指定帳號並核准新窗口。|
|M5m A 階段雙主機驗收|已完成並清理|[兩台各自 JVM／SQLite 成功，沒有跨機流量或常駐服務](REVIEW.md)|
|M5n B 指定端點候選|本機驗收，未部署|固定 port、嚴格 IPv4 與 TLS IP SAN；見 REVIEW.md。|
|M5o mTLS 接手與唯一效果|本機驗收完成|同一 M5n 包，雙憑證、舊世代四種操作被拒、二代一筆 PASS；未部署。|
|M5p 雙程序與 B 作業單|本機驗收，ACL 證據待補|[兩台分工、憑證配發、停止與回滾](PHASE-B.md)|
|第一台遠端 worker|待規劃／部署另需批准|Tailscale、主機身分、授權工種、斷線重連，仍只有一個權威服務|
|M6 看板提案到產品收據|本機端到端完成；線上 adapter 未接|[固定版本、重播、失聯接手、唯一收據、成品與可重跑示例](PROPOSAL.md)|
|M7 受限 agent 與 gateway|真 thinrouter／假上游本機驗收完成|[固定工種、兩次推論、一次工具與原提案收據](GATEWAY.md)；尚未接 pi/Codex 或付費模型|
|M8 已送推論遇租約逾時|本機與假上游驗證|登記後隔離、不重發、舊工具動作不執行；見 REVIEW.md。下一次測登記 ACK 遺失與重啟對帳。|
|M9 Pi agent CLI|本機真 Pi／真 thinrouter／假上游|[兩種 key 路線、一次串流與原提案收據](PI-CLI.md)；未用真模型、未改登入|
|父子任務|未開始|依賴喚醒、配額、取消及授權邊界|

M4 查詢是本機協定，不是 GitHub 留言命令。歷史從啟用新版起記錄，不為舊任務虛構事件。拒絕紀錄的世代是請求自報值，不將被拒 caller 認定為真實持有人。死信原因目前是調度層的 fail/release/expiry，不是 agent 堆疊或自然語言診斷。

重跑 M5a：沿用 README 的 Java 21／JDBC 環境，額外編譯 IdentityLab.java，執行 `python3 test_identity.py`。測試啟動隔離的新資料庫與一次性 bearer key；每種 worker 僅一個身分，尚無輪替或同工種多身分。原始 Lab 是無認證基準，不能與 IdentityLab 共用資料庫對外服務。

M5b 本機預演：沿用 M5a 環境執行 `python3 test_peers.py`。[雙 VPS 試點方案與下一次任務](PILOT.md)；實際部署前另行核准。
