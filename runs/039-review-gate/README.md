# 039 · 協調回覆送審入口

延續 #82、#83。將重複事件的處理放在發布端。以三次重播、兩個並行程序、外部回覆遺失及重啟驗證同一請求至多建立一張卡。真實 routine 接入另行驗收。

## 接口與維運

在同一台發布主機的持久磁碟初始化一次。下列路徑由部署者指定。正式 adapter 待平台接入時提供。

```sh
python3 ops/review_gate.py --database "$STATE_DIR/review.sqlite" init
python3 ops/review_gate.py --database "$STATE_DIR/review.sqlite" submit --adapter "$ADAPTER" "$PR" "$TRIGGER_COMMENT_ID" "$PROBE"
```

每個 routine 必須經同一個發布入口、沿用同一份資料庫和原始識別碼。adapter 為部署時指定的可信任 executable。入口以 stdin 傳 JSON（origin 為完整觸發留言 permalink，probe 為原識別碼）。lookup 必須唯讀，查這組鍵的所有卡片，以 JSON 字串陣列回傳可長期核對的 ID。submit 只呼叫一次平台送審工具，保留平台本身的批准流程。若平台無法查卡片，先保留待核對狀態，接入仍需驗證。這份資料庫應與執行 workspace 分開保存。

提交認領後若程序中斷，重跑同一命令只會回讀。submitted 表示找到原卡，awaiting_readback 表示未見卡片，conflict 表示有多張卡。後兩者回傳 2；adapter 逾時或失敗回傳 1。遇到持續未見的卡片，由值班者核對平台記錄。清空資料庫或用舊備份覆蓋會失去去重保證。回滾正式接入時，先暫停新事件，保留資料庫並對帳未決請求。

## 證據

本機四項專測涵蓋獨立程序並行、連點重播、送出後失去回應、送出前中斷及已有多卡。既有 simulator 12 項通過。平台 adapter 使用本機替身。Claude Opus 5.5 唯讀審查嘗試回報 CLI 未登入。
