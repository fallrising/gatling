# 027 · 從工單請求工作包預檢

只改預檢的入口。在開啟、由 owner 建立、有唯一主機標籤的工作包 issue 新增獨立留言 `preflight hzv`。驗收有效包、缺檔、更正後重新請求、重播去重及零入列。沿用既有開發核准命令。

## 重跑

1. 在 fallrising/gatling 建 owner issue，唯一的 gatling 主機標籤選擇已啟用 development 的 worker。正文填入 v1 JSON，issue 欄位使用新工單號，source_sha 使用含規格與驗收檔的 main 完整 SHA。
2. 先指向不存在的規格檔，以 owner 身分新增獨立留言 `preflight hzv`。預期同單回覆缺少的路徑與重試方式。
3. 更正正文的規格路徑，再新增一則同樣的留言。確認主機、任務規格、函式、固定版本、驗收案例數、可複製的批准行與交付位置。
4. 各對帳兩次，以留言 ID 核對每次請求只有一則回覆。以兩個包摘要檢查 development 下的 approvals、jobs、pending、started、executions、workspaces、receipts 均無該鍵。只有另送 develop 命令才會進入既有批准流程。

GLM-5.3 獨立檢查提出重播、編輯及送出回覆時中斷。沿用 outbox 以留言 ID 固定一次結果，新增留言代表重新讀取。暫時性傳輸錯誤由後續對帳重試。批准仍由接單時重新計算的工作包摘要約束。
