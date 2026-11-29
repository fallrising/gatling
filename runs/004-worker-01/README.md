# 004 單機無人值守啟動 Codex

固定 002 測試材料與 Codex；變因為 B 機常駐程序自行取件。核定一次後須自動啟動、回傳實測 SHA、四項測試及退出碼。重複事件與結果不明的中斷皆不得造成再次啟動。

## 歷史預檢：臨時啟動（正式安裝見下節）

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

## 固定安裝與接手

B 機使用 SSH 別名 `hzv`。中控經 SSH 維護服務，owner 在對話或 PR 核定派工。對話核定由中控代貼至指定 PR，再以公開收據核對。每輪保留計畫、worker 完整版本、目標 SHA、派工識別碼、核定／認領／收據網址、時間與安裝紀錄。

| 項目 | 位置 |
| --- | --- |
| 受版控的 systemd user unit | `runs/004-worker-01/gatling-004-b.service` |
| hzv 上的獨立 checkout | `~/.local/share/gatling/checkout` |
| 已安裝的 user unit | `~/.config/systemd/user/gatling-004-b.service` |
| 持久認領與收據 | `~/.local/state/gatling/004-b-01` |
| 查詢運行紀錄 | `journalctl --user -u gatling-004-b.service` |

從中控連到 hzv。首次安裝時先確認目的地與既有服務；checkout 缺少時從 fallrising/gatling 建立，取出審查過的完整 commit。升級時先確認服務已交回收據或處於可接手狀態，核對工作目錄乾淨並記下舊版 SHA，再 fetch 與 checkout 新 SHA。從 checkout 根目錄執行：

```sh
install -Dm644 runs/004-worker-01/gatling-004-b.service ~/.config/systemd/user/gatling-004-b.service
systemctl --user daemon-reload
systemctl --user enable gatling-004-b.service
systemctl --user restart gatling-004-b.service
systemctl --user show gatling-004-b.service -p FragmentPath -p Result -p ExecMainStatus
```

回退時切回記錄的舊 SHA 和對應 unit，重新載入並啟動。更新與回退均保留持久狀態。此實驗只有一筆派工；已收件後啟動應正常退出，並保持同一份 receipt。下輪應使用新派工 ID 並保留本次收據。主機的實際版本與驗收結果見 run.json。
