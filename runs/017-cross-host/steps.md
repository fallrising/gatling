## 017 重跑與唯讀查詢

從有兩台已核准 VPS 之 SSH 別名的中控執行。每次給一個全新 attempt；若資料庫已存在，程式會停止以保留上次的狀態。

```sh
python3 -B runs/017-cross-host/replay.py --authority hzv --workers hzv de-1 --attempt my-replay-01
ssh hzv 'python3 -B ~/.local/share/gatling/016/runs/016-lease/lease.py ~/.local/state/gatling/017/my-replay-01.sqlite my-replay-01'
```

1. 中控透過 SSH 標準輸入輸出啟動兩個 VPS worker。在 hzv 建立該次 SQLite 資料庫；每個 worker 各有一條獨立權威連線。權威端先核對 016 仲裁程式的摘要。
2. 核對兩個 worker 的 machine-id 摘要相異，再用兩個執行緒同時派送 claim。兩次請求須在首代租約到期前到達，恰有一個成功。
3. 保留先取得租約的 worker 程序與舊 token。第一代到期後，另一台取得下一代。喚醒舊 worker，驗證 renew、release、effect 與 reconcile 都被拒絕。
4. 新 worker 在自己的主機查詢 gatling-005.path 狀態，將 active 寫為固定工作的結果，補登收據兩次。重開唯讀連線確認唯一效果與唯一收據。
5. 結束 SSH 程序，保留權威端 SQLite 供排障。Git 只保存步驟、版本與驗收摘要。

本輪中控在實驗期間轉送 worker 與仲裁者之間的訊息。此拓撲可驗證實際跨 VPS 爭用同一權威，常駐隊列及中控斷線後的自主接手仍須單獨驗收。實驗沒有新增常駐服務、機器互信憑證或對外連接埠。
