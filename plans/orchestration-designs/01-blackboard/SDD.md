# 01-blackboard：系統設計

## 工單與唯一寫入入口

本機 SQLite 保存 ticket(id, spec_rev, state, holder, generation, lease_until)、decision、artifact、submission、acceptance 及 outbox。工單目錄提供唯讀投影。所有寫入經協調服務，時鐘與認證身分由服務提供；worker 只可存自己的候選產物。每次提交綁定工單、規格版本及候選內容摘要。複查者只能接受仍有效的候選摘要。

claim(id, expected_rev, ttl) 在短寫交易確認未認領或租約已逾期，增加世代，指定 holder 及到期時間，再回傳世代。append、submit、handoff 在同一寫交易要求 holder 等於呼叫者、世代完全相等、租約仍有效及版本相符。交接時原子保存摘要、決策、成果引用與待辦，然後清除 holder。斷電時交易全部提交或回滾。重複提交同一 submission_id 時核對內容摘要；衝突即報錯。外部操作只以替身測試；無法查回效果時停在待確認。

## 可重播試驗

固定兩個合成 repo、一個測試時鐘、兩名 worker 和同一份狀態快照。兩組各 10 分鐘；基線把相同資訊分散到兩份工作紀錄，試驗組只改用共享工單。記錄接手者找到正確版本、待辦所需時間及人工補述次數。每次競領最多兩次，無進展即交還 owner。

| 條件 | 操作 | 可觀察預期 |
| --- | --- | --- |
| AC1，無持有者 | 同步釋放 A、B 兩個 claim | 恰一方成功，另一方收到 busy；贏家身分不預設 |
| AC2，A 租約過期，B 已取得新世代 | A 帶舊世代提交；另以偽造較大世代提交 | 兩次均拒絕，decision、submission 及工單不變 |
| AC3，A 交接後退出 | B 只讀工單並回報候選版本、下一步與待決問題 | 與預存答案一致；worker 提交後仍無接受紀錄 |
