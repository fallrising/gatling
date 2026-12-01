# 產品決策與部署帳本

設計基準：[計畫](../../plans/task-scheduler-lab/README.md)。進度：[TASKS.md](TASKS.md)。試點邊界與停止條件：[PILOT.md](PILOT.md)。本頁是給下次 review 的證據索引；**合併 PR、產生候選包、批准部署、完成部署是四個不同事件**。

|決策與適用範圍|為什麼這樣選；保留的限制|證據|
|---|---|---|
|單機以 SQLite 短交易、租約世代仲裁|防止舊持有人覆寫；不承諾外部推理只執行一次|#72、#75，test_lab.py、test_windows.py|
|持有人身分與工種分離，入口綁定 peer 與 bearer|同工種仍不能交換租約；未證明真實 tailnet ACL|#78、#79、#81、#84|
|Debian 13 x86_64 為雙機試點基準|現場 PATH 無 java；Ubuntu CI 產物不是部署候選包|#89、#90、#92，RUNTIME.md|
|M5j 以四份已核對的 Debian .deb 建置，按成品 digest 指認候選包|避免 builder 隨手取現有 JAR/JDK；保留 notices。沒有採用「把最新版裝到 VPS」或「把 CI 綠燈視為簽章」。固定輸入不保證重建位元完全相同，也不取代授權審查。|debian13.inputs.sha256、build-locked.sh、下方事件|

## 2026-11-30 UTC · M5j 候選包，未部署
- 來源 commit：`fb471cfcf4e7b937095abfb5466c5f5e51653672`。四個版本與 SHA-256 來自本機 Debian 13 APT 套件索引，逐項與快取 .deb 對照。lock 檔 SHA-256：`3a2eb81e4fb3dc0430ebf9001580f67e8555dcba5c65a4827a8a47b6725be248`。
- 重跑：在實驗目錄 `bash build-locked.sh /private/deb-cache /private/new/pilot`。無網路下載、無系統安裝。先校驗全部四個輸入，再解壓至新暫存目錄，打包四份 copyright、輸入清單、ABI、BUILD 與逐檔摘要。
- 嘗試與修正：首次複製 JDK notice 時因 JRE 尚未解壓而失敗，未取得候選包。改成全解壓後收集 notices。用四個損壞輸入重測，檢查失敗且未建立輸出。
- 通過證據：封存與解壓逐檔校驗、四份 notices、解壓目錄的 mTLS 合成 worker 完成與結案；CI 另測拒絕錯誤輸入與 runner 平台的普通包，不宣稱 CI 重建同一份 Debian 成品。
- 候選封存 SHA-256：`183254676c9fde966f91ef82c1b543d5a550ddbb96ac0577db0870c0c99c7acd`。本機保留於 `$XDG_STATE_HOME/gatling/scheduler-pilot/artifacts/<來源commit>/pilot.tar.gz`（預設 `~/.local/state`）。沒有公開上傳二進位或密鑰。
- **部署紀錄：NOT_DEPLOYED。** 環境僅本機；無部署批准、無遠端包傳輸、無服務啟停、無 ACL 變更、無遠端回滾。候選包是否准入與供應鏈簽章／授權仍須獨立審核。

## M5k · 分階段核准案，NOT_DEPLOYED
本機用 M5j 的確切封存重驗 digest、解壓、無系統 Java PATH 的 JDBC 寫讀與清理。另測錯包於解壓前拒絕。設計決策：現包只支援 loopback；先提請兩台各自的短暫相容性驗收，不把它當作跨機或 ACL 驗收。[範圍、窗口、回滾與待決策](APPROVAL.md)。本輪沒有 SSH 傳輸、遠端啟停、改 ACL 或部署批准。

## 2026-11-30 18:03:08–18:03:14 UTC · M5l A 階段啟動前停止（NOT_DEPLOYED）
- 批准：owner 在本次會話核准 [#94 的 A 範圍](https://github.com/fallrising/gatling/pull/94)，不是 B 的跨機部署。執行／清理責任人：本輪 agent。候選來源、成品 digest 同 M5j，實查本機檔案摘要與核准值一致。
- 第一站 scheduler：嚴格驗證 SSH 主機金鑰、Self.ID 與既有私有映射相符；Python 3.13.5、sha256sum 可用，/tmp 可用逾 12 GiB。既有 SSH 使用者 UID 非零，但沒有足以認定該帳號為核准案所指專用執行帳號的證據。這不是判定帳號不存在或不安全。
- 結果 BLOCKED_BEFORE_TRANSFER；無遠端驗收退出碼，host_smoke 未執行。沒有傳包或腳本、建立帳號、啟停程序、改 ACL 或檔案。第一站未通過，第二站未接觸。未產生試點資料，無回滾操作。重新排程前先由 owner 指定可用帳號與窗口。
- 增加唯讀 phase_a_account.py：預期名稱須由操作者根據批准指定，不從登入名稱倒推出授權；比對本機實際／有效 UID 與名稱。成功也只代表帳號條件符合，不代表部署獲准。

## 2026-11-30 UTC · M5m A 階段完成，暫存執行後清除
Owner 在本輪會話指定沿用兩台既有非 root SSH 帳號並指示執行；沿用 [A 核准範圍](APPROVAL.md)，不含 B。執行及清理：本輪 agent。來源 `fb471cfcf4e7b937095abfb5466c5f5e51653672`、成品 SHA-256 `183254676c9fde966f91ef82c1b543d5a550ddbb96ac0577db0870c0c99c7acd`，使用基準 `341068d84ba75d5ed5aaf8358da6c585183f6a40` 的 host_smoke.py。

|角色|UTC 開始／完成|程序退出|驗收與清理|
|---|---|---|---|
|scheduler|18:09:53–18:09:58|0|account_gate matched；包與逐檔校驗、包內 Java 啟動、JDBC 寫讀 ready 成功；無試點 JVM、專用目錄已刪除|
|remote-worker|18:09:58–18:10:03|0|account_gate matched；同一份包、同一套本機驗收與清理均成功|

實際動作：依序核對 SSH host key、穩定 node ID、UID／有效 UID、Python、sha256sum 與可用空間；傳入候選封存與腳本至各自私有暫存目錄，核對腳本 hash，分別跑一次 loopback 測試。兩個測試均由 host_smoke 停止子程序並回收資料庫；外層另查無該目錄之存活執行檔，再刪除上傳物並確認目錄消失。本輪沒有 sudo、系統套件變更、常駐服務、tailnet 監聽或 ACL 變更。結果：**A 已驗收且清理，B 未批准／未執行**。這不是跨機 mTLS 領單或故障接手的證據。

## M5n · B 端點候選，本機驗收，NOT_DEPLOYED
- 決策：維持三參數的 loopback 預設。只在明確提供第 4 個參數時切換到指定 IPv4、TCP/18443。只接受 canonical tailnet CGNAT IPv4（本機預演另許 127.0.0.1）；對非 loopback 的 bind 必須確認地址屬於本機啟用中的 tailscale0。不是授權檢查或路由證明。控制／SQLite 端仍在 loopback。
- 新程式來源 `7f7053944a23781a760169957dee9331c627404f`，成品 SHA-256 `345062ec3974ede80a25284e1f1bbc070db27c5a11465e7249b8bc1968acc0c3`。使用原 Debian 鎖定輸入，新包不沿用 A 的 digest 或批准。
- 本機解壓成品：原模式、指定 loopback:18443 + 正確 IP SAN 完成 mTLS claim/done；同一 CA 但只有 DNS SAN 時 Java worker 在握手中拒絕，任務仍 ready。測過 wildcard、公網／非候選位址、格式錯誤等拒絕。沒有在 VPS 或 tailnet 上綁定、送包、調 ACL、配發憑證或啟停服務。無遠端回滾項目。
- 下一輪：讓合成 worker 支援有界的接手預演（暫停首代續租、二代接手、舊結果拒絕），先跑完整本機流程。B 的有效 ACL 與私有 pin 配發仍需核實並另行呈准。

## M5o · 指定 mTLS 入口的完整接手預演，NOT_DEPLOYED
- 產品決策：只驗換代不足以證明交付唯一；同時驗舊持有人不能產生待發布意圖、權威端接受哪一代完成，以及效果端究竟收了幾份。不將只含 task ID 的收據單獨當作 worker 身分證明。
- 使用 M5n 原封存（SHA-256 `345062ec3974ede80a25284e1f1bbc070db27c5a11465e7249b8bc1968acc0c3`），重新核對摘要、解壓與逐檔清單；不修改 Java 程式或候選包。`PILOT_BUNDLE=/path/to/unpacked python3 test_node.py --explicit --handoff` 在暫存資料庫與私有測試 CA 上執行。兩個合成 client 使用不同 cert、bearer，均經 IP SAN 驗證連入 127.0.0.1:18443；只有控制端能入列／發布。
- A/gen1 有效時 B 領不到；A 停止續租，B 在有界窗口取得 gen2。B 持有期間 A 的 renew/release/fail/done 全部 STALE，這時 publish 無工作。B 完成後發布一次，重播 EMPTY。讀回歷史、權威端終態及替身 sink：gen2 持有人一致、唯一 PASS、outbox 空。這不是實際網路斷線、模型執行或兩 VPS 間的可用性證明。
- 首次 CI 在較早的雙行程競領回歸遇到既有合法 BUSY（SQLite 短鎖逾時），測試只允許 EMPTY 而失敗；未合併。修正斷言為恰一個 gen1 領取者，另一個必須是 EMPTY 或 BUSY，不在錯誤訊息回顯租約。
- 部署紀錄：本次僅本機與 CI，未連 VPS、未送包／發證、未變更 ACL 或服務。B 未核准。下一步：整理 B 執行窗口的私有證書配發、實際 ACL 證據、不同節點上的操作分工與逾時回收，列明 blocker 後另提批准。

## M5p · 不共用 lease 的雙程序演練，NOT_DEPLOYED
決策：每台執行獨立的有限步驟 actor，只能對 `dev:x` 做核定的 A 或 B 操作；lease 留在各自記憶體，控制者以公開 checkpoint 推進順序，不靠共享 token 指揮接手。兩套測試憑證同機分開載入，這是程序與協定驗證，不是 OS 使用者隔離。原 M5n 封存未改，重新核對 SHA 與解壓清單後驗收兩個獨立 Python 程序：B 首次 EMPTY、取得 gen2 後 A 四操作拒絕且無可發布意圖，B 完成後只出一份 PASS。另見 [B 作業單、輸入 digest、權限門檻、分工與清理](PHASE-B.md)。本輪只有本機與 CI；未 SSH、發放實機憑證、送包、開放遠端服務或變更 ACL。B 尚未批准，無遠端回滾。

## M6 · GitHub 替身 → 固定工作包 → Java 接手 → 可回讀的產品收據
目的：在沒有部署／模型授權的條件下，完成使用者從看板看到交付的產品閉環，而非再做一輪單機網路預檢。設計、重跑方式、限制與依賴盤點見 [PROPOSAL.md](PROPOSAL.md)。

|決策|程式與驗證|
|---|---|
|以來源留言 ID 去重決策，以 repo/PR/head/規格摘要去重工作|proposal_bridge.py 保存 immutable snapshot；重送／併發、改版、跨 PR、非 owner、編輯過的留言各有測試|
|仍用原 M5n Java 成品，不替換已驗過的租約與發布機制|模擬入列已成功但回應遺失，重建 bridge 重送後 Java DB 只有一筆工作；兩個程序經 mTLS 換代，gen2 交付 checklist|
|不能只信模型自報 PASS 或任意人的 GitHub 留言|先比對產品 bytes 與 Java 終態，再將內容定址附件與 receipt 回原提案；寫入成功但 timeout 後重啟、暫不可見不重發、唯一可信留言補登，衝突 quarantine|

本地產物與工作歷史已脫敏留在 examples/m6；可只用收據中的 fixture ref 從看板替身取回 checklist。實查原批准 #11、合成 PR #17、唯一有效 bot receipt #2、gen2，產物 SHA-256 `93a6e95879b07cbd8cb21306d106b52cf158d8e785024cad6389223e88ae9e15`。部署：NOT_DEPLOYED；沒有線上 webhook、模型費用、VPS 存取或 ACL 變更，無服務需回滾。實際 GitHub 寫入限實驗程式的交付 PR／CI。

## M7 · thinrouter 離線工具回合，NOT_DEPLOYED
決策：先替換 M6 的推論邊界，不更動調度或 A/B 部署授權。固定 newclear 來源與 Cargo.lock，實際建置 thinrouter；重用官方假上游，而非假裝 HTTP 替身就是 gateway。固定工種摘要、一期兩個模型回合與一次 add 工具，拒絕其他動作；只有 B 能取得合成推論 key。實測 A 失聯 → B 接手 → 工具結果 → 內容定址附件 → 原看板唯一收據；兩筆合成用量可分別從 gateway 和 upstream 核對。[操作、樣本與限制](GATEWAY.md)。本輪未部署，沒有向 VPS 傳包、改 ACL、發放真 key 或產生模型費用；本機短暫程序已停止。下次優先測試推論中斷、超出租期及重送不明時的成本與結案規則。

## 2026-12-01 UTC · M8 推論結果不明，NOT_DEPLOYED
產品決策：還沒開始推論的工作可由下代接手；已持久登記 begininfer 的工作若失去租約，寧可隔離，也不把不明成本當作零再發一次。登記主鍵為 task，不是 attempt。合作型 worker 在每次發送前及取回回覆後核對租約；純 add 與後續送交仍不是外部效果的原子交易。請求可能在登記後從未送出，仍保守隔離。未新增人工解除隔離或計費對帳工具。

驗證：本機重建 Java 21 包、執行 thinrouter 固定版與假上游。正常流程保留兩回合及原 PR 收據；另用新資料庫讓一次已計入 gateway usage 的回應在 worker 邊界等待到租約過期，peer 領單引發隔離。舊回應未執行 step、無第二回合／重送、done 被拒、publish EMPTY。不是實際廠商斷線或付費測試。無 VPS 連線、送包、ACL 或常駐服務變更，無遠端回滾；新 runtime 不繼承舊包核准。

路由：`fallrising/kernel@eb1a66633d2f1ad3a0a4d3171c60e57713b06eef:agents/cli-workers/skills/cli-team/references/owner-routing-prompt.md`。主控實作；獨立 Claude Code 2.1.326 / `claude-opus-5-5`（medium、唯讀無工具、無子任務）審查 `8ebe8cd..dbaf97b` 行為 diff 與本機測試報告。結論 **ACCEPT，無阻擋項**，未由 reviewer 自行重跑。非阻擋缺口：未分別隔離只靠 due 的拒絕、真 actor 登記 ACK 遺失、reserved fail/release 與 restart 測試；fault report 含依斷言填寫的計數，不是費用帳本。審核指出 product 暫存檔可能先於被拒的 done，不可單靠檔案認定交付。未啟動無關的美術／研究角色。

## M9 · 真 Pi CLI／獨立 thinrouter 憑證路線，NOT_DEPLOYED
原生 Pi 登入保留，不讀取或轉交原生憑證。新增合成工種 `offline-pi-text-v1`：B 於獨立 agent dir 啟動 Pi CLI，只給當輪 gateway inference key，經 M8 登記與 lease 檢查回報已批准的產物。實際 gateway 計量與假上游分別只有一筆，M6 的原提案收據可校驗。[證據與重跑](PI-CLI.md)。未使用真實上游、未改使用者 Pi 設定、未連 VPS 或變更 ACL，無遠端回滾。

分工採 `fallrising/kernel@eb1a66633d2f1ad3a0a4d3171c60e57713b06eef:agents/cli-workers/skills/cli-team/references/owner-routing-prompt.md`。主控實作；Claude Code `claude-opus-5-5` (medium、無工具唯讀) 審查 `2217f4c..3cf08e1` 的 diff 與測試報告，**ACCEPT**，未自行重跑。非阻擋：工具關閉與 auth 隔離屬配置而非線上封包證明、尚未鎖全 npm 遞移依賴、Pi 失敗時後置 artifact 上傳可能略過。無外部美術／研究分工。

## 後續紀錄規則
每次嘗試新增事件，不覆寫失敗紀錄：UTC 起訖、owner／批准連結、目標角色、來源 SHA 與包 digest、實際改動、驗收證據、結果（未部署／失敗／已部署／已回滾）、回滾負責人與復原查證。沒有做的操作明記「未執行」，不把預案寫成實績。主機 ID、位址、憑證和 ACL 全文只放私有位置。
