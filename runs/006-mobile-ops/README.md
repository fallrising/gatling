# 006 手機唯讀服務操作與 GitHub 收據

固定 hzv、GitHub #17 與 005 的測試工作。驗收服務完成後自行回報、重啟與失敗重送不重跑原工作。status hzv 唯讀查詢指定服務。

## 手機入口

hzv 的工單為 https://github.com/fallrising/gatling/issues/17 。手機 GitHub 新增一則全文 `status hzv` 的留言會取得佇列服務狀態，`verify hzv` 送入既有 005 唯讀工作隊列；每個留言 ID 是獨立派工，重查沿用同 ID。新增第二則 verify 代表新派工。一般留言不執行。與 owner 共用 GitHub 身分的 Bot 亦有相同能力，故僅開放這兩個唯讀操作。結果標記含 host 與派工 ID。每分鐘對帳；回報失敗下輪重試並核對遠端完整收據。既有本機完整收據保留，公開工單只顯示摘要。

## VPS 初始配置

在 Debian/Ubuntu 的服務帳號先跑 ops/prepare-vps --check。全新主機可選 --install 補缺少的 Git、Python、gh 系統套件；提供 SSH 與 systemd user manager 後再繼續。腳本會列出 agent CLI、Tailscale 與 cloudflared 是否可用。

適用已有 SSH、Git、Python 3、GitHub CLI、登入的 Codex、可用的 systemd user manager 的 Linux 帳號。從固定 Gatling checkout 的明確 commit 執行，例如 hzv 的 ~/.local/share/gatling/mobile-ops。新主機先分配自己的 host ID、專屬 GitHub 工單。執行 ops/init-vps HOST_ID ISSUE_NUMBER 會檢查依賴、核對既有 005 版本、初始化持久狀態、安裝 user units 與保存版本紀錄 ~/.local/share/gatling/mobile-install.tsv。重跑相同參數可用。若檔案已有不同設定，先比對再遷移。跨登出與重開機需 user manager 長駐，檢查 loginctl show-user "$USER" -p Linger。

## Agent 登入與輪替

在主機本人的 TTY 運行 ops/init-agent github、codex（device auth）、codex-key（遮蔽輸入 OpenAI key）、claude 或 pi。工具沿用各家原生登入與儲存設定；已登入的主機可跳過。Pi 的 /login 可選 OpenAI、OpenCode 或 DeepSeek，依當地版本提供 OAuth 或 API key 原生輸入，保存於服務帳號的 Pi 設定。輪替時只更新選定 provider，再用其原生狀態與小任務驗證。不要把 key 放在工單或版本控制。啟用其他 agent 工作者須另定其執行與驗收契約。

## 手機 SSH 與 Access

手機若已加入 tailnet，可用 SSH client 連 VPS 的 tailnet 名稱，需 SSH 身分和 ACL 允許。瀏覽器 SSH 則需 Cloudflare Access 應用、指定 hostname、登入政策與 Tunnel 到該主機的 SSH。正式配置前確認 zone、允許的身分、伺服器帳號及既有 tunnel；先驗證允許/拒絕登入再交付。瀏覽器 SSH 為互動維修，工單只接受固定操作。
