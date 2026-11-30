# 019 · 中控離線後由第二台 VPS 接手

沿用 016 仲裁、017 的兩台 VPS 及唯讀工作，將中控的即時轉送改為兩個 systemd user timer 與同一張動態工單。驗收派送 SSH 結束後 hzv 取得第一代即退出；de-1 接手第二代後檢查本機 verifier 狀態，hzv 原子結案，兩台均留下同一收據代數。

## 重播

1. 在兩台既有啟用 linger、gh 已登入的主機使用相同已核准 SHA，從 checkout 執行 `runs/019-offline/install`。單元與 SHA 固定的 checkout 路徑列在 `~/.local/share/gatling/offline-019.tsv`。de-1 可透過既有中控 SSH 傳入 Git bundle，免新增機器互信。
2. 在 fallrising/gatling 建立新的 owner 工單。分別在 hzv 執行 `python3 -B runs/019-offline/offline.py enqueue authority ISSUE --inject-first-exit`、在 de-1 執行 `python3 -B runs/019-offline/offline.py enqueue successor ISSUE`。工單編號由派工決定。每台持久保存獲准的 ticket；同角色重送可安全讀回。
3. 在 hzv 用 `systemd-run --user --on-active=20s --timer-property=AccuracySec=1s /usr/bin/gh issue comment ISSUE -R fallrising/gatling --body 'gatling 019 start'` 排程起跑，退出派送 SSH。後續訊息由兩個 VPS 的 timers 自行送出。每次 tick 只接收指定工單、符合固定格式的 owner 留言。
4. hzv 首次 claim 後以 75 退出，systemd 再次啟動仲裁。de-1 提出 claim；hzv 於租約到期後授予較高世代。de-1 確認本機 gatling-005.path active 並回報帶 token 的結果。hzv 經 016 SQLite 仲裁核對與結案，兩台均記錄 finished.json。
5. 從 hzv 執行 `python3 -B runs/016-lease/lease.py ~/.local/state/gatling/019/ISSUE/authority.sqlite ISSUE` 查看事件及收據。兩台皆可讀 `~/.local/state/gatling/019/ISSUE/ticket.json` 和 `finished.json`。暫停服務可執行 `systemctl --user disable --now gatling-019.timer`，保留票據與 SQLite；重新啟用可繼續對帳。

重播故障須在 authority 工單明確指定 --inject-first-exit。正常模式直接等待 successor 請求。每張工單最多核發兩次 successor 租約；用盡時兩端記錄 BLOCKED，保留原始權威狀態供值班查詢。

## 邊界

工單同時保存有界協定的傳輸訊息及人可讀收據。兩機共用 GitHub owner 身分，可辨識准許的帳戶；actor 欄位無法鑑別是哪一台 VPS，權限範圍維持唯讀服務查詢。SQLite 權威只有 hzv 一個節點；本輪故障點是首位執行程序在 claim 後停止，hzv 整機失聯的容錯留待獨立實驗。角色與 repo 為本輪固定條件，一般開發任務另行定義。重試 POST 回應遺失時由下一個 tick 先回讀同一訊息，SQLite 收據以工作 ID 唯一。已完成票據會略過 GitHub 查詢。
