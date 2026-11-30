# 016 · 過期 worker 恢復

固定單一 SQLite 權威儲存端與無害的效果表。A 取得租約後暫停，B 於過期後取得下一世代。驗收 A 恢復後無法續租、釋放、寫入效果或收據；B 的效果已存在時只補登一次收據。唯讀查詢需能重建接手時間線。

## 重跑及排障

在 checkout 根目錄執行下列命令，資料庫使用全新路徑。第二條可以隨時重查。hzv 此輪保留在 `~/.local/state/gatling/016/attempt-01.sqlite`，checkout 在 `~/.local/share/gatling/016`。
```sh
python3 -B runs/016-lease/replay.py ./attempt-02.sqlite
python3 -B runs/016-lease/lease.py ./attempt-02.sqlite handoff
```

租約、效果、收據與事件都由同一台主機的 SQLite 仲裁。每個寫入交易先取得寫鎖，讀權威端時間，再比對 owner 與 token。A 是等待恢復訊號的子程序，B 在另一個程序操作。效果表代表可核對的無害操作。GitHub 留言等外部寫入需要另行處理失去回應、重複送出與補登。005、015 的常駐 worker 仍沿用其原有隊列。

## GitHub 入口盤點

本輪實查三台主機的 gatling-mobile.timer 均為 active；服務依指定 issue 讀取 fallrising/gatling 的留言。hzv 對應 #17、de-1 對應 #20、hzd 對應 #22。hzv 的 005、015 path units 監看本機的 pending 目錄。Grok 端的 repo 與事件訂閱由 Grok 設定獨立決定。
