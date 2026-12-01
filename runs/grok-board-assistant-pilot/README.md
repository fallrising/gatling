# Grok 看板助手單機試點

本輪以十張來源卡、假時鐘及獨立的來源、接收器、兩個 worker、發布程序執行設計中的兩組重播。每組使用自己的 SQLite 檔案。從 repo 根目錄執行下列指令可保留兩組資料庫，並從唯讀介面查看私人總覽。將最後一個參數改為 `projects` 或 `custom` 可查看十張卡及原串收據。[SDD](../../plans/grok-board-assistant/SDD.md)

```sh
pilot_dir=$(mktemp -d)
PYTHONPATH=simulator python3 -B -m board_assistant.replay --directory "$pilot_dir"
PYTHONPATH=simulator python3 -B -m board_assistant "$pilot_dir/poll_and_event.sqlite" summary
python3 -B -m unittest discover -s simulator -p 'test_board_assistant.py' -v
```

| 從點名到可審草稿（模擬秒） | 僅巡覽 | 巡覽加事件 |
| --- | ---: | ---: |
| 第 10 秒點名，事件於第 11 秒送達 | 53 | 3 |
| 第 20 秒點名，刻意遺失事件 | 43 | 43 |

兩組在 0、60、120 秒巡覽，第 120 秒也全量核對。巡覽耗時 1 秒、生成草稿耗時 2 秒。兩則提問都在第 90 秒取得替身批准，第 91 秒回讀原串。事件組把第一份草稿提早了 50 秒。固定的批准時點讓這 50 秒轉成較長的待批時間。兩組截至第 180 秒各呼叫模型替身 2 次、送審 2 次、回讀 2 則，未知終態皆為零。來源讀取數計入來源版本查詢、掃描頁、全量查詢及公開回讀。逐筆時間與數量可查[重播收據](comparison.json)。

## 故障收據

| 驗收 | 可重跑的觀察 |
| --- | --- |
| AC1 | 私人總覽為 8 案正常、1 案缺證、1 案待決。查總覽後公開留言仍為零。 |
| AC2 | H2 專測附原串連結。舊 head、整體 CI、失效收據、缺條款與多候選各產生缺口說明。 |
| AC3 | 兩個程序競逐同一鍵。發布程序在預留後退出時，重啟只查回且留言為零。在張貼後退出時，重啟取得原 permalink，留言恰一則。 |
| AC4 | 聲稱 KC 同意的提問進入私人待決卡。私人決定可另擬公開文字，由批准介面核對確切版本。 |
| AC5 | 游標與頁面一起回滾。重疊掃描、接續未完頁、全量找回過窗提問及安靜時段均有斷言。 |
| AC6 | 更動問題、head、候選清單會使舊批准失效。預留後的舊稿零張貼，兩個檢視保留相同版本、原串與待核對原因。 |

所有延遲與批准都來自本機固定軌跡。真實 Grok 的核准卡、GitHub 留言的最終可見性、正式平台的成本及跨主機競爭仍待實測。替身在最後核對與張貼之間共用 SQLite 交易；實際 connector 能提供的版本保證須依其介面驗證。[驗收測試](../../simulator/test_board_assistant.py)
