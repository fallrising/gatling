從 fallrising/gatling 的 #88 與 docs/grok-bot.md 接手。針對 #86 正式接口限制，先設計並離線驗證兩段流程：發布端持久授予一次送審機會，routine 取得機會後才可呼叫 connector；中途當機或未知保持待核對。驗收兩個並行執行與重啟不會再取得一次機會。正式啟用需另取得 KC 在 Grok 聊天批准並保存舊設定。
