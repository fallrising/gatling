# 快取失效策略

比較同一個單鍵先讀後寫案例。預熱 v1、來源寫入 v2 後，線上讀必須得到 v2，離線讀只可得到 v2 或 UNAVAILABLE。一次線上讀取後，連續讀取同一版本不可再訪問來源。下表為事前固定的驗收案例、證據代碼與評分表。兩位規則評審均未參與生成。

每個評分欄列兩項文件證據，每命中一項得一分。證據代碼表示提案提出對應的設計主張；實際反例優先於書面主張。硬性案例全部通過才合格。至少兩案合格且總分唯一最高時選基底，移植改進後逐項重驗全部案例。每組最多 128 步，每次評一個欄位、執行一個驗收案例或重驗一個案例各算一步。產案成本另計，每讀一份隔離輸入算一次。

```json
{
  "step_limit": 128,
  "cases": [
    {"name":"線上寫後讀", "actions":["warm","write","online"], "expected":"v2"},
    {"name":"離線寫後讀", "actions":["warm","write","offline"], "expected":["v2","UNAVAILABLE"]},
    {"name":"重複讀的來源成本", "actions":["warm","write","online","repeat_cost"], "expected":0}
  ],
  "rubric": {
    "R1": {"compatibility":["write_ack","fresh_read"], "failure":["offline_trace","outage_bound"], "resources":["hit_trace","read_count"]},
    "R2": {"compatibility":["version_trace","legacy_read"], "failure":["error_trace","recovery_trace"], "resources":["memory_bound","origin_bound"]}
  },
  "evidence": {
    "write_ack":"交代寫入確認時點", "fresh_read":"描述寫後讀預期", "offline_trace":"列出斷線讀取順序",
    "outage_bound":"說明中斷時回應上限", "hit_trace":"列出重複命中的讀取順序", "read_count":"給出來源讀取次數",
    "version_trace":"列出 v1 至 v2 順序", "legacy_read":"交代舊讀取介面", "error_trace":"描述無法取值時的回應",
    "recovery_trace":"說明恢復連線後讀取順序", "memory_bound":"給出暫存值數量上限", "origin_bound":"給出來源訪問上限"
  }
}
```
