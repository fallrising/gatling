# M9｜Pi 執行任務，thinrouter 提供推論

**兩種憑證路徑，不混用。** Pi 的原生 provider 繼續使用原本的登入／API key；可用 `pi auth check --provider NAME --no-refresh` 查 readiness（不加 `--credentials`），不要導出 key。本機 opencode-go 與 openai 都回 ready；這不是餘額、授權範圍或實際模型呼叫證明。另一條路是 Pi 的獨立 `gatling-thinrouter` provider；Pi 只拿 gateway 發的 inference key，由 thinrouter 持有上游授權。不可只把內建 provider 的 baseUrl 改掉而沿用它的登入。這次 Java 隊列只驗後者；沒有直接連登入廠商，也沒從本機抽取訂閱憑證。

`offline-pi-text-v1` 是新的批准摘要。A 失聯後 B/gen2 登記 begininfer，先 renew，再啟動真正的 Pi 1.7.0 CLI 收取 Chat Completions 串流。CLI 在新的 HOME、agent dir 與 cwd 執行，不繼承 worker bearer、真實 provider key、admin token 或使用者設定。`models.json` 只參照 `$GATLING_INFERENCE_KEY`，只指向 loopback thinrouter、單一 model；關閉 tools、extensions、MCP、skills、session、context files、啟動網路及自動重試，程序限時 10 秒。`--offline` 不禁止已配置的推論請求。這是可信本機配置，不是 OS 沙箱。CLI 返回後再次核對 lease，失權不交付。收據的成功依據還包括固定產物 bytes 及 Java 終態，不只看 CLI exit code。

**實測與邊界**：`pi_journey.py` 從全新 gateway DB 對帳，只有一次 HTTP 200、`gatling-pi-text → demo-text`、真串流，最後一份可信產品收據。`examples/m9/` 有核准輸入、成品、收據與 Pi 證據。`pi.json` 的工具／登入欄位描述啟動配置，不是系統呼叫稽核或對每個 HTTP 欄位的觀測。本輪不測 agent 寫檔、真模型品質、付費或訂閱轉發條款。不得把 `ready` 或假上游成功當作實際計費測試。

**重跑**：沿用 GATEWAY.md 的固定 newclear checkout、thinrouter binary、當前的 PILOT_BUNDLE、openssl 與 keytool。在實驗目錄：

```sh
python3 test_pi_inference.py
python3 pi_journey.py /path/to/newclear /path/to/thinrouter "$(command -v node)" "$(realpath "$(command -v pi)")" /tmp/new-pi-evidence
python3 verify_proposal.py /tmp/new-pi-evidence
```

CI 使用 Node 24.14.0、臨時安裝固定版本的 Pi，不登入，下載建置與安裝依賴需要網路。未提供 npm 全部遞移套件的 lockfile。下一步可在獨立可丟棄 workspace 小範圍驗證程式碼 patch（先禁 shell、限可寫範圍、獨立測試）；真模型路線先決定 provider/model、費用與重試上限。
