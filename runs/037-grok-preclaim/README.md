# 037 · Grok 在送審前認領同一則回覆

## 產品決策

採用 #80 回報的實際工具邊界。只測同一 bot 的不同 routine 執行能否在呼叫 addIssueComment 前共用 /workspace 的原子認領；測試不需變更 routine 設定或對 VPS 派工。

## 程式與步驟

1. 發出一次具有新識別碼的原請求，再發出一次指向它的重播事件。兩次執行以同一個原請求 permalink 為鍵。原子建立實驗專屬認領記錄，保留至覆盤；只有建立成功的執行可以呼叫一次張貼工具。
2. 各次執行在實驗目錄單獨記錄事件 ID、認領結果和是否呼叫張貼工具。重播若只見既有認領就停止；無法使用共用狀態也停止。若讀回時已有回覆，沿用原連結。
3. 驗收需要兩個實際執行的紀錄、一個取得認領、一個遇到既有認領、一次送審及唯一可關聯的 GitHub 協調回覆。只看到一則公開留言不足以證明兩個執行共用狀態。

## 驗證結果

#80 的能力回報屬 bot 側自述。#76 歷史曾有三則公開回覆，037 開始時 GitHub 僅列出其中一則，變動原因未知。

### 實機結果

[原請求 A](https://github.com/fallrising/gatling/pull/82#issuecomment-7284923929) 和[重播 B](https://github.com/fallrising/gatling/pull/82#issuecomment-7284924709) 指向同一個原始請求。Grok 回報 B 在 00:36:25（UTC+8）先以 mkdir 取得 claim，A 在 00:36:38 遇到既有 claim 後停止。兩次執行各自留下 metadata，送審共一次。這部分依據 [Grok 的執行回報](https://github.com/fallrising/gatling/pull/82#issuecomment-7284989192)，Codex 未直接讀取 Grok 的 /workspace。

GitHub 端用下列唯讀命令讀回一則配對回覆。結論適用於本輪同一共用目錄、相同原請求、兩次喚醒；正式 routine 的掛接、持久化及程序中斷時的對帳另行驗收。

```sh
python3 -B ops/grok_ack.py 82 7284923929 gatling-037-preclaim-01
```
