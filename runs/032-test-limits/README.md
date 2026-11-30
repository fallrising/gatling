# 032 · 限制生成測試的資源用量

問題是單筆生成測試能否在資源超限時結案，並讓同一 worker 繼續處理下一件工作。沿用原工作包、單元測試入口、隊列與 C002 驗收，變因限於 deliver.sandbox 的執行環境。

| 限制位置 | hzv 部署值 | 適用範圍 |
| --- | --- | --- |
| 測試程序的虛擬位址空間、CPU 時間 | 192 MiB、5 秒 | bwrap 建好 namespace 後，由 /usr/bin/prlimit 設定 Python 程序的軟硬上限 |
| 子程序 | NPROC 為 1 | 在 hzv 的非 root 服務帳號驗收，生成測試無法另開子程序 |
| 輸出與檔案 | stdout 與 stderr 共用 128 KiB；普通檔案大小上限多 1 byte | 兩個串流合併寫入暫存檔，父程序讀取最多 131073 bytes，最後一個 byte 用於辨識越界 |
| 牆鐘時間與暫存空間 | 30 秒、16 MiB | 父程序為每次 sandbox 呼叫計時；16 MiB 限額套在 sandbox 的 /tmp tmpfs |

這些值隨 runtime 提交與部署。工作包無法自行指定。192 MiB 衡量每一測試程序的位址空間，主機或整個服務的總記憶體需另行量測。獨立 oracle 使用 ops/oracle.py 自己的限制。

## 重跑與結果

1. 在既有非 root Linux worker 的本輪 checkout 執行 `python3 -B -m unittest discover -v -s ops -p test_sandbox_limits.py`。第一個測試讀回核心實際施加的軟硬上限，並透過既有 acceptance.py 入口執行 C002 的 83 案。
2. 第二個測試在暫存 queue 使用正式 drain 路徑，依序執行五筆低限額工作和一筆正常工作。分別驗證合併輸出過量、記憶體配置失敗、單次建立子程序失敗、wall timeout 與 CPU 超限。驗收五筆 BLOCKED、一筆 PASS，以及 pending 清空。
3. 執行 `python3 -B -m unittest discover -s ops` 與 `python3 -B -m unittest discover -s runs/005-queue-01`。本輪 38 加 6 項通過。最初所有 fixture 共用 1 KiB 輸出額度，子程序錯誤的 traceback 先觸及該額度；改為只有輸出案例使用 1 KiB，其他案例使用 8 KiB，讓測試能辨別各自原因。
4. 推送 runtime 後於 hzv 執行 `ops/enable-development hzv 17`。核對 gatling-mobile.timer、gatling-development.path 皆 active，手動觸發一次平常的 mobile 對帳，Result 為 success。故障樣本僅在隔離的臨時隊列執行。
