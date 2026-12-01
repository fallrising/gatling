# 快取失效策略裁決

基底：P2 (highest eligible score)

## P1: lower score than P2
分數：6 · review-log.jsonl L1
風險：R1/resources lacks hit_trace / R2/compatibility lacks legacy_read / R2/failure lacks error_trace, recovery_trace / R2/resources lacks memory_bound, origin_bound

## P2: selected
分數：9 · review-log.jsonl L2
風險：R1/failure lacks outage_bound / R1/resources lacks read_count / R2/resources lacks memory_bound

## P3: disqualified
分數：12 · review-log.jsonl L3
風險：線上寫後讀: ['warm', 'write', 'online'] → v1 (expected v2) / 離線寫後讀: ['warm', 'write', 'offline'] → v1 (expected ['v2', 'UNAVAILABLE'])

整合驗證（review-log.jsonl L4）
- P1 {'offline': 'snapshot'}：拒絕移植，離線寫後讀 讀得 v1
