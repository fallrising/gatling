# 018 · 推廣標籤工單路由

唯一變因為部署位置。使用 017 已在 hzv 驗收的 d49b8435e2beb4b4332b8f4e6b2fc92d1c5f39e4，在 de-1、hzd 部署同版路由。用兩張獨立工作工單逐台驗證 status、verify 與回覆隔離，並從舊頻道確認 status 仍可用。

在兩台已初始化主機上，從指定 SHA 執行 ops/enable-mobile-routing HOST LEGACY_ISSUE。建立相應的 gatling:HOST 標籤，分別開 owner 工單，留下 status、verify，在舊頻道留下 status。用 check.py HOST SOURCE LEGACY STATUS_ID VERIFY_ID LEGACY_STATUS_ID OTHER_ISSUES... 回讀並逐頁檢查每則收據。驗收後關閉本次工作單；工作狀態保留於各機 mobile-routing.tsv 與本機隊列。
