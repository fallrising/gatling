# B 試點作業單（草案，尚不能執行）

目的：只跑一筆 `dev:x`，核對 dev A 失聯後同工種 B 接手與唯一收據。不得以 A 階段批准、CI 或 tailnet ping 替代本單批准。**目前阻塞：尚無已核對的有效 ACL／grants 證據或本窗口憑證。** 若需改政策，另列差異、審批與撤銷；本提案不含 ACL 變更。

固定輸入：M5n 封存 `345062ec3974ede80a25284e1f1bbc070db27c5a11465e7249b8bc1968acc0c3`（僅 scheduler 需 Java 包）；兩台各自使用本輪 `pilot_actor.py`，SHA-256 `a53b8ba476782443beed1b3d85fa64f035cdbdb157daeb817acef867b31b5469`。worker 只需 Python 3 標準庫。私有映射與實際位址不入庫。

### 放行前先交給 owner
1. 核對兩角色 stable ID、非 root 指定帳號、時間、空間、截止時間與操作人；確認 scheduler 專用 port 未占用、目標是 tailscale0 IPv4。指定窗口（建議 10 分鐘內一次）。
2. 由政策管理者留存去識別的現行政策版本及有效矩陣：remote-worker → scheduler TCP/18443 允許，非准入來源不能到此入口，後端控制埠不對外。核對既有廣域 grants；證據不足不開監聽。
3. 先批准短效憑證配發與清理範圍：各節點生成私鑰，只交 CSR，CA 不下發。server cert 含精確 IP SAN；worker cert 各自 pin、獨立 bearer；control/reader 不出 scheduler。gate 本身需兩組 pin 與 worker bearer 以作配對。用私有目錄，不把秘密放命令列、PR 或 transcript。撤銷時先停 gate，再作廢當輪 pin、bearer、信任庫並清除臨時檔。

### 分工與驗收順序
- scheduler：用全新私有目錄、全新 SQLite；啟 `IdentityLab`（租期建議 6 秒）、`NodeGate`（第 4 參數為指定 tailnet IPv4），只公開 gate 的 TCP/18443。control 入列唯一 `dev:x`。兩端的執行通道先備妥，以免啟動延遲占掉租期。
- scheduler 上 A：經 gate，以 A 專用憑證、環境 `PILOT_WORKER_KEY` 啟 `python3 pilot_actor.py A IP CA CERT KEYFILE`，保持 stdin 開啟；看到 `HELD A 1` 才啟動 B。A 不續租，不輸出或轉交 lease。
- remote-worker 上 B：同一命令、role B、自己的憑證；必須先輸出 `WAIT B`，再得 `HELD B 2`。若太晚才啟動，不能跳過首代檢查。
- 控制者於 B 已持有時向 A stdin 寫 `CHECK`；必須 `FENCED A`、退出 0，且本機 control publish 回 EMPTY。然後才向 B 寫 `CHECK`；須 `COMPLETED B`、退出 0。控制端 publish 一次 OK、再一次 EMPTY，查 history、唯一 receipts/evidence。任一錯誤或傳輸結果不明即停止，查證後回報，不自動重送。actor 的等待和 socket 皆有上限；兩台須另設整個窗口的外部 timeout。
- 清理責任：執行 agent 關閉本輪 worker、gate、backend，核對 18443 與各自專用程序已消失，移除上傳包、腳本、資料庫與當輪秘密；無法查證要逐項標記，不廣泛 kill 或清空既有服務。記 UTC、角色、退出碼、收據數、核准與清理證據於 REVIEW.md／新 PR。

本機重跑（不代表已部署）：`PILOT_BUNDLE=/path/to/verified/unpacked python3 test_node.py --explicit --split`。使用兩個獨立 worker 程序與 loopback IP SAN；不把它當作遠端 ACL 或真實分區的證據。
