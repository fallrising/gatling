# 008 第二台 VPS

固定版本與工作類型，單一變因為主機從 hzv 改為 de-1。已完成 SSH、不同 machine-id、套件預檢、user linger、固定 checkout 與離線測試。Codex 發行檔 SHA256 a2342a8f7f68f088be30620ccfe9cb84162c93a6b56177855961cda3ed6be392。專屬工單 [#20](https://github.com/fallrising/gatling/issues/20) 提供 `status de-1` 與 `verify de-1`。部署版本為 393d2c46177a80df825bd331743ed28f386caff6，登入身分與版本記在 run.json。

## 首次驗收與修復

單檔 Codex 0.172.0 能登入且退出 0，但缺少同版本的 codex-code-mode-host 時無法呼叫工具。首次正式驗證如實回報 FAIL；獨立測試通過。以乾淨 checkout 重現後核對官方 rust-v0.172.0 發行檔，將 codex-code-mode-host-x86_64-unknown-linux-musl 裝到同一個 ~/.local/bin，壓縮檔 SHA256 為 20b0a4bcf332415a5997914c943d04af6c3627af0c379fdbf65400550e352bb4，並安裝 Debian bubblewrap。實跑固定 worker 以驗證工具調用與最終 SHA，再向 #20 送出新留言取得獨立派工收據。擴展下一台主機時，將實際執行工具的 smoke test 列為登入後驗收。
