# 036 · 重複批准同一則協調回覆

## 產品決策

KC 回報在 Grok 端點了三次。035 的同一個觸發留言、同一個識別碼在 GitHub 出現三則協調回覆。兩項觀察不足以分辨是同卡重按、多張卡，或多個 routine 分別提交。三則內容都指向 #66 的原交付。這輪驗收單機模擬器如何吸收重複確認。[035 公開紀錄](https://github.com/fallrising/gatling/pull/76)

## 程式變更

批准後、呼叫張貼前，以原始留言 permalink 與 probe 作 SQLite 主鍵。第一個確認提交持久認領並固定批准文字的 SHA-256，再執行至多一次張貼；其他確認只讀回執。PR 推送版本、觀測時間、草稿或卡片 ID 均不會產生第二份張貼權。碰到矛盾回覆回報 conflict，已嘗試但查無效果時保留 awaiting_readback；值班者須核對外部證據。這也意味著剛認領就當機可能留下零則留言。

回讀沿用 ops/grok_ack.py 的來源帳號、觸發 permalink 與識別碼比對，再核對內容雜湊。實驗的前提是每個發送端使用同一份持久資料庫，傳入已獲批准的完整文字，且傳輸層的 post_once 至多呼叫一次。共用帳號的 GitHub 回覆是可見效果的證據，無法識別個別 client。

## 驗證結果

在 hzv 的獨立 checkout 執行：

```sh
python3 -B -m unittest discover -v -s simulator -p test_reply_publish.py
python3 -B -m unittest discover -s simulator
python3 -B -m unittest discover -s ops
```

- 三個獨立連線同時確認不同草稿，替身發布一次。後續確認取得相同留言連結。
- 模擬回應遺失及清單延遲可見，先回報待對帳；看見留言後採用原連結。
- 寫入者在張貼後退出，另一程序沿用原資料庫與留言，新增張貼次數為零。
- 認領後在張貼前中斷，重試保持待對帳。已有三則匹配留言時回報衝突並保留現場。
- 專項 5 項、完整 simulator 11 項、ops 40 項通過。前者包含於 simulator 總數。

## 接入真實 Grok 的驗收條件

先確認審查卡批准後、實際 POST 前能否進入共用處理器，及同一個 GitHub 觸發是否可跨 routine 傳遞。如果卡片直接提交已排程的 GitHub 寫入，Gatling 內的模擬器無法攔截。此時需要 Grok 平台的單次消費機制，或將最終張貼交給可共用認領狀態的發布端。真正接入後另開新探針，驗收同一請求經重複確認只留下唯一的協調回覆。
