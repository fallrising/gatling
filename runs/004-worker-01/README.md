# 004 單機無人值守啟動 Codex

固定 002 測試材料與 Codex；變因為 B 機常駐程序自行取件。核定一次後須自動啟動、回傳實測 SHA、四項測試及退出碼。重複事件與結果不明的中斷皆不得造成再次啟動。

## 機器 B 一次性啟動

在 B 的獨立 checkout 切到本 PR 的已核對 head。以有 GitHub 留言權限及 Codex 登入的 B 機使用者執行。只在一台機器、一個 OS 帳號啟用本實驗；跨機互斥留給下一輪。GH 使用 fallrising 身分，能以該帳號留言的整合也在相同信任邊界內。

從 repo 根目錄執行以下命令（Linux systemd user session）。若既有 user manager 未設定登出後常駐，量測期間保留登入。此 transient unit 用於本輪；重開機後需重新啟動。

```sh
command -v gh codex python3 git
gh api user --jq .login
codex login status
systemd-run --user --unit=gatling-004-b --setenv="PATH=$PATH" \
  --property=Restart=on-failure --property=RestartSec=30 \
  "$(command -v python3)" "$PWD/runs/004-worker-01/worker.py"
systemctl --user status gatling-004-b --no-pager
```

請先向中控回覆 ready，記錄實測 PR head、服務狀態、CLI 版本。若服務環境缺少登入所需環境變數，回報缺口。憑證保留在機器。

## 正式核定與收件

由 owner 在本 repo PR #14 新增一則留言，全文僅以下一行。此固定派工只有一次。GitHub 分支與其他留言內容不會成為執行指令。

```text
approve gatling-004-b-01 60b91a865b41ab1c6370a6ec73657da20af1b80c
```

worker 每 30 秒查詢一次；先留下本地持久認領，再回貼 claimed，然後從本機 checkout 複製固定版本並啟動 read-only Codex。核對 Codex 最終回覆的 SHA，再由 worker 獨立重跑兩項驗證。最後將 SHA、Codex 退出碼、驗證輸出與退出碼回貼同一 PR。PASS 需兩邊皆成功。收據內容來自固定驗證命令，本機 Codex 對話不公開。以 GitHub 核定與收件時間，另計等待與人工介入。

若中斷，重啟時優先重送已保存的結果；結果未知標記 BLOCKED。保留 ~/.local/state/gatling/004-b-01 供核對。查看 journalctl --user -u gatling-004-b；提前停止用 systemctl --user stop gatling-004-b。

## 本輪覆盤

先前由人到兩台機器貼提示。此版把等待與執行移到 B 的 user service，增加一次主機設定，以及一份防重啟的本機紀錄。派工固定在程式內，正式樣本與節省的人工分鐘待 B 機回報。
