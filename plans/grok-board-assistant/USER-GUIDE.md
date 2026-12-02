# Grok 看板助手使用手冊

想看十個開發 session 的進度時，先讀私人例外清單；有人在原串點名詢問驗收條件時，再看綁定該版規格與 PR head 的回覆。這份手冊操作的是單機、多程序的離線試點。來源留言、Grok 草稿、人工批准、公開討論串都由本機 fixture 提供；可用它驗證流程，實際張貼 GitHub 與 Grok 私聊須另行接線。

## 取得本手冊實測版本

使用 Git、Linux、Python 3.11 以上及支援 `RETURNING` 的 SQLite 3.35 以上。示範固定在 PR #129 的公開 commit，避免新提交改變重播結果。在 Gatling 根目錄執行以下命令，程式碼與資料都放進獨立暫存目錄，原工作區可繼續使用。[受測原始碼](https://github.com/fallrising/gatling/tree/480d2a6e89526b4c5d79c162fbe0dc6baf8e47ca/simulator/board_assistant)

```sh
work=$(mktemp -d)
revision=480d2a6e89526b4c5d79c162fbe0dc6baf8e47ca
git init -q "$work/source"
git -C "$work/source" fetch --quiet --depth=1 https://github.com/fallrising/gatling.git "$revision" &&
    git -C "$work/source" checkout --quiet --detach "$revision"
```

## 啟動重播，讀取私人總覽

沿用同一個 shell。兩組重播各自建立 SQLite 資料庫，每次完整重跑都請換新的資料目錄。取得程式碼後，以下步驟可離線進行。

```sh
(
    set -e
    cd "$work/source"
    export PYTHONPATH=simulator
    python3 -B -m board_assistant.replay --directory "$work/data" > "$work/comparison.json"
    cmp "$work/comparison.json" runs/grok-board-assistant-pilot/comparison.json
    python3 -B -m board_assistant "$work/data/poll_and_event.sqlite" summary
    python3 -B -m board_assistant "$work/data/poll_and_event.sqlite" projects > "$work/projects.json"
    python3 -B -m board_assistant "$work/data/poll_and_event.sqlite" custom > "$work/custom.json"
    python3 -B -m unittest discover -s simulator -p 'test_board_assistant.py'
)
```

`cmp` 成功時無輸出。私人總覽中 8 張卡正常、1 張缺資料、1 張待 owner 決定。兩個 JSON 看板各顯示 10 張卡，都能循 `card_key` 和原串連結找到同一個請求。輸出中的 `fixture://` 連結只識別試點資料。

`comparison.json` 記錄兩張卡收到 `/ask-grok 核對 AC2` 後的處理。第一張卡從點名到草稿，僅巡覽組花 53 個模擬秒，增加即時事件後為 3 秒。第二張故意漏掉即時事件，兩組都等補掃，均為 43 秒。兩組的批准時點相同，各有 2 次模型替身呼叫、2 個送審預留、2 則可回讀的回覆；這些數字可分辨通知變快與實際批准時間。[固定比較紀錄](https://github.com/fallrising/gatling/blob/480d2a6e89526b4c5d79c162fbe0dc6baf8e47ca/runs/grok-board-assistant-pilot/comparison.json)

## 資料流

來源、模型、發布和批准均使用本機替身。發布端先預留單次送審，再查回原串，畫面以回讀結果判定是否已回覆。[資料流圖](DATA-FLOW.md)

來源、接收器、兩個 worker 與發布端使用獨立的 OS 程序。每組資料庫內保留草稿與收據，唯讀檢視可於重播結束後重新開啟。看板文字要求調整規格或合併時，會建立私人待決卡；要對外回覆仍需另批該版本的正文與目的地。[產品與驗收條件](PRD.md)

## 失敗時如何判讀

- 卡片顯示缺證時，先核對候選 PR、head、規格版本及 AC 條款摘要，再查看對應專測。草稿保留缺口原因；只有整體 CI 綠燈仍無法回答某條 AC。
- 狀態為 `needs_recheck` 時，保留原 request 與已預留紀錄，先查原串。預留後尚未送出就退出可能留零則留言；張貼後退出則可能查回唯一符合的 permalink。重複送審會破壞一次性約束。
- 受測版的 45 項專測通過。另測到一項租約缺口。當 worker 於第 12 秒領取 15 秒租約，若到第 28 秒仍無其他 worker 接手，原 worker 仍可交稿。接手後世代不同會拒收舊稿。要驗收共用 scheduler，還應驗證「租約剛到期、尚無人接手」也會拒收。[交稿檢查](https://github.com/fallrising/gatling/blob/480d2a6e89526b4c5d79c162fbe0dc6baf8e47ca/simulator/board_assistant/coordinator.py#L102-L111) · [整合設計](SDD.md)

## 業務邏輯與程式審查

- **Claude Code Opus 5.5** 核對決定與張貼分開批准，並提醒 `compose` 依關鍵字分流。離線試問「修改上限為六」會建立私人待決卡，改問「把上限從三調到六」只得到一般澄清。另在已回答 AC2 的卡加一筆無關 AC1 收據，狀態改為 needs_recheck，原串仍只有一則留言。看見待核對時應比對實際變動的證據。
- **agy Neon** 指出 `store.board` 用固定的 AC2 計算卡片證據狀態。我們在同卡加入 AC1 的失敗收據並保留 AC2 通過，直接查 AC1 為 gap，自訂看板仍為 ok。核准前要逐條核對相同 head 的收據。`publication.publish` 的最後檢查與追加留言在本機替身內完成，真實平台張貼期間改版的行為仍待接線驗證。

本節核對的程式版本為 [480d2a6](https://github.com/fallrising/gatling/tree/480d2a6e89526b4c5d79c162fbe0dc6baf8e47ca/simulator/board_assistant)。
