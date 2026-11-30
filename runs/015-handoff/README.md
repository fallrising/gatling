# 015 · 派送端離線後接手

沿用 005 的單機持久隊列。固定一種唯讀工作，以 014 的 GitHub 工單與固定版本的 README、run.json、next.md 作為新 Codex 的全部業務上下文。驗收目標為自動喚醒、辨識上次結果與下一步、按工單回填收據。驗證缺必要決策時回報 BLOCKED。保留時間、版本與結果。

## 安裝與重播

於 hzv 將此版本 checkout 至 `~/.local/share/gatling/015`。確認服務帳戶具備既有 gh、Codex 登入及 linger；安裝與重播命令如下。每個新實驗用新的 attempt ID；重送同一 ID 只讀原收據。工單、來源 repo、SHA 與 run 路徑固定於 JOB。

```sh
cd ~/.local/share/gatling/015
python3 -B runs/015-handoff/handoff.py init
install -m644 runs/015-handoff/gatling-015.service runs/015-handoff/gatling-015.path ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now gatling-015.path
systemd-run --user --on-active=20s --timer-property=AccuracySec=1s --unit=gatling-015-replay-02 /usr/bin/python3 -B "$PWD/runs/015-handoff/handoff.py" enqueue --id replay-02
```

排程成功後退出 SSH。由 user manager 執行入列、喚醒與收據回填。這個實驗的延遲 timer 只用於分隔派送端退出與任務開始時間。停用後續喚醒用 `systemctl --user disable --now gatling-015.path`。

## 值班查詢

- 找不到工作時查 `systemctl --user status gatling-015.path gatling-015.service`，以及 `~/.local/state/gatling/015/jobs/<id>`。
- `pending/<id>` 表示仍在排隊或處理中；`started/<id>` 記錄首次執行時間；`receipts/<id>` 保存本機結案結果。工單留言保存成功回傳的摘要。
- 看見 BLOCKED 時，比對上述時間、工單收據、worker 版本與 `journalctl --user -u gatling-015.service`。若已產生外部效果，先回讀再決定補登或重試。原 attempt 與收據應保留供追查。
- 單機 flock 隨程序退出釋放。Codex 有 300 秒執行上限。若舊執行結果不明，沿用 005 的 BLOCKED 策略。跨機租約、租約續期與過期 worker 的寫入隔離另行實驗。
