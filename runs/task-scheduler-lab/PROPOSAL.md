# M6｜從一份提案到看板上的一份可取回交付

**可直接 review 的成品**：[已批准版本](examples/m6/approved.json) → [第二位 worker 寫出的 checklist](examples/m6/checklist.txt) → [原提案收據、版本與工作歷史](examples/m6/receipt.json)。這三個檔案來自一次實際本機 run，不是線上 PR #17 的資料。僅檢查既有樣本需 Python 3：`python3 verify_proposal.py examples/m6`。

## 如何重跑
在本目錄執行，使用 Linux、Python 3、openssl、JDK 21 的 keytool，以及 M5n 已解壓的執行包。或依 RUNTIME.md 建立自己的 Linux 測試包；不需 GitHub token／模型 key／VPS。

```sh
export PILOT_BUNDLE=/absolute/path/to/unpacked
python3 test_proposal_bridge.py
python3 test_node.py --explicit --proposal --export /tmp/new-proposal-evidence
python3 verify_proposal.py /tmp/new-proposal-evidence
```

export 必須是新目錄；SQLite 替身、CA、worker bearer、lease 與私鑰不匯出。CI 另外上傳 `offline-proposal-receipt` 供下載 7 日；Git 內範例可長期 review。不得用 `python -O` 跳過測試斷言。

## 三個不同的權威來源
1. **看板替身**持久保存 repo/PR/head/驗收清單、owner 留言、bot 收據和內容定址附件。事件只提供留言 ID；bridge 回讀原留言及該 PR 的快照。不信任 PR 內寫的指令，不執行 repo 程式碼。`OWNER=101` / `BOT=202` 都是 fixture ID，不是線上設定。
2. **Bridge journal** 在同一交易內保存決策和固定工作包。來源 repo、PR、head、title、checks 都參與摘要；相同事件或多則相同批准只對應一個 task，第一次批准為來源。修改提案後舊摘要不能入列，已批准快照則不被覆寫。控制端 add 回應不明時，以相同 ID 重送，Java 唯一鍵去重。
3. **Java 隊列**持有租約、狀態、效果意圖與執行收據。兩個獨立 Python 假 agent 經過真正的 Java mTLS gate，各自持有 cert/key。A/gen1 停止續租，B/gen2 接手。A 的遲到操作全拒絕；B 對固定資料產生 checklist，控制端發布並讀回終態。這個工種是固定轉換，沒有呼叫 LLM。

## 怎麼判定「報完了」
Bridge 比對已批准的輸入、產物 bytes、Java succeeded 與當代完成事件，保存可用 hash 取回的附件。向原 PR 寫入含 approval、版本、task、generation、artifact_ref/digest 的收據。替身在成功儲存留言後故意遺失回應。新 bridge 從磁碟恢復；不可見時保持 uncertain，不再 POST。唯一、同 PR、出自 bot 且正文一致才補登 sent；衝突隔離。不同作者的同 marker 留言不能冒充送達。匯出驗證只證明內容一致，不是數位簽章。

## 適用邊界／下一步
這是可信本機下的一種工種，不是可接任何人 PR 的服務。替身的讀取與交易行為不等同 GitHub；尚無 webhook 驗簽、真實 API 分頁／限流、授權撤銷、工作歷史分頁對帳、大型檔案處理。只有單一成功完成事件且在目前歷史頁可見才回報；否則保持未結案。送達結果不明且一直查不到時，寧可停等人工查證，不推論可安全重貼。CLI 不會把 GitHub PR、Issue 或測試 PR 合併。維護本 repo 的實際交付 PR 是另一回事。

**可重用的依據**：`ops/package.py:digest/admit/reconcile` 已示範正規化摘要、owner 批准和 readback；本實驗借其語義，不引用帶部署狀態的執行器。另盤點 [newclear/PROJECTS.md](https://github.com/fallrising/newclear/blob/699590379d3a55c32b3b9b4da6fc1bbe4a95de7e/PROJECTS.md)：`gateways/pokercase` (thinrouter) 是訂閱憑證多協定 LLM gateway 候選，有假上游離線步驟；`systems/clarkq` 是 HTTP queue，`systems/ojbquay` 有重試／DLQ。後兩者標示 dormant，未導入或宣稱可直接替換 Java 租約語義。下一步可先接 thinrouter 的**本機假上游**驗證一次受限 agent 呼叫；線上模型、GitHub 寫入與 B 部署各需獨立範圍與授權。
