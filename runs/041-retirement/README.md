# 041 · VPS 實驗執行入口退場

依 KC 指示停用三台 VPS 已盤點的 Gatling user units。實驗狀態、安裝檔與版本供之後重建查核。驗收為入口不再啟用、沒有執行中的實驗 worker，並核對本機隊列與收據。

## 現場收據

快照位於各主機的 ~/.local/state/gatling-retirement/，包含原 enabled 清單、停用前後 unit 狀態、安裝 TSV 及 Gatling unit/drop-in 定義封存。狀態庫仍保存在原主機。

| 主機 | 原啟用入口 | 快照 | mobile routing commit |
| --- | --- | --- | --- |
| hzv | 005、015、development.path，019、mobile.timer，004-b.service | snapshot.eQrSrVBL | 45fe80c1baea91bda1fcaf3cbd2a63dbf1a32e3f |
| de-1 | 005.path，019、mobile.timer | snapshot.DdxflZiE | 7272d4688e89a943ff4955acebc4901f03e9c543 |
| hzd | 005.path，mobile.timer | snapshot.fSEZna6b | 7272d4688e89a943ff4955acebc4901f03e9c543 |

每台 user manager 回讀均為零個 loaded Gatling unit。unit files 為 disabled 或 static。依安裝路徑比對 /proc 的命令及工作目錄，無相符程序。三台的本機 pending、started 缺 receipt、mobile outbox 缺 sent 均為零；hzv 的 development blocked-outbox 缺 reported/reconciled 為零。019 仲裁庫保有一筆 lease、一筆 effect 與一筆 receipt。以上為退場當下的本機觀察，GitHub 新留言在暫停期間仍可能累積。

## 復用與版本切換

先選定主機、工種和完整 SHA。用快照中的安裝 TSV、unit 定義與原 enabled 清單核對入口及執行 checkout。要重新接入真實工單前，先核對停用期間的 GitHub 命令、本機游標、資料格式與收據；只啟用本次需要的角色。要測試其他歷史版本，使用獨立狀態與測試工單。正式部署前另做乾淨環境的重建、切換、回滾驗收。
