# M7：已批准工種 → 真實 thinrouter → 假上游 → 工具結果回到原提案

[輸入](examples/m7/approved.json) · [產物](examples/m7/checklist.txt) · [提案收據](examples/m7/receipt.json) · [gateway 證據](examples/m7/gateway.json)

沿用 M6 的看板替身與已核准快照，新增 `operation=offline-add-v1`。它是另一個摘要，不能挪用舊 checklist 批准。只有取得第二代租約的 worker B 獲得一次性推論 key；它沒有 admin token、排程器 control／reader key 或廠商憑證。M7 當時未改 M5n 封存。從 M8 起推論必須先透過 `begininfer` 登記；重跑當前 journey 必須用當前 checkout 重建 runtime，不可沿用缺此協定的舊包。

B 的 Python agent 使用真實 thinrouter `/v1/chat/completions`，只允許兩回合：向本機假模型送出已批准需求；接到一個 `add` 動作時，驗工具名、call ID、參數與型別（只允許整數 2 與 3），在 worker 內計算後回送 tool result。同一模型若再請求工具、輸出不符或傳輸失敗，停止；沒有 shell、猜測補值、付費呼叫或無界重試。交付 bytes 取自第二回合回覆，bridge 依固定驗收規則獨立重算期望值。`checklist.txt` 是沿用既有匯出檔名，M7 內容是計算結果。

重跑（Linux，先完成 RUNTIME.md 並設定 PILOT_BUNDLE；Python 3.11+、openssl、keytool 在 PATH）：

1. Checkout `fallrising/newclear` commit `699590379d3a55c32b3b9b4da6fc1bbe4a95de7e`，包含 `gateways/pokercase`。保持來源乾淨；該目錄以 Rust 1.99.0 執行 `cargo build --locked --bin thinrouter`。完整固定容器版本及指令見 `.github/workflows/scheduler.yml`。
2. 於實驗目錄執行 `python3 test_tool_agent.py`，再執行 `python3 gateway_journey.py /path/to/newclear /path/to/thinrouter /tmp/new-gateway-evidence`，輸出必須是新目錄。`python3 verify_proposal.py /tmp/new-gateway-evidence` 查核收據與產物。
3. Gateway 使用原專案 `offline_walkthrough.Gateway` 與 `offline_fixture.Fixture`：全新 HOME、資料庫、loopback 入口、合成 key，HTTP 代理只准 fixture 目的地，不連真實上游。這是本機測試配置，不宣稱是 OS 網路沙箱。建置可能需要從 crates.io 下載鎖定依賴。
4. 比對同次實測的 gateway usage 和假上游 events：恰 2 次 HTTP 200，各使用合成 input 5/output 3 tokens，只有一次純函式 add。digest 為該次本機 binary，不表示 CI 重建同 digest。只匯出白名單欄位；不保存 API key、原始 HTTP 內容、admin DB、臨時證書或 lease。

**適用界線：** 這證明 agent 工具回合通過真 gateway，不證明模型自主解題、pi/Codex 已整合或真實訂閱可用。M8 在每回合前後向權威端續租；HTTP 回應已延遲到租約過期時，不解析為工具動作。發送前持久登記整個兩回合推論工作；登記後逾期、主動 fail 或 release 都隔離，不自動重跑。登記成功但 ACK 遺失也可能無費用卻需人工查證。這不是對廠商計費 exactly-once 的承諾，亦不是外部有副作用工具的原子 fencing。B 跨 VPS 的核准與 ACL 狀態均未改變。
