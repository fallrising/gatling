# 03-ensemble 本機試點

從 repo 根目錄執行。輸出路徑須為新目錄；固定 seed 4 可重播本次公開案號。移除 seed 可重新洗牌。

```sh
python3 -B -m unittest discover -s plans/orchestration-designs/03-ensemble -v
python3 -B plans/orchestration-designs/03-ensemble/ensemble.py /tmp/ensemble-demo --seed 4
```

[spec.md](spec.md) 固定快取契約、失效案例、評分項與步數上限。[fixtures](fixtures) 提供生成替身的結構化提案。每個替身讀自己的題目及輸入。匿名器只傳遞允許的策略與證據欄位；產案目錄和身份表保存在執行者本機。兩個裁決組使用同一份匿名目錄。這個檔案介面用於合作式離線替身；真模型或不受信任的程序需要另外驗證隔離。

| 執行目錄內的路徑 | 用途 |
| --- | --- |
| `spec.md` | 開始產案時保存的題目與規則。各案取得同一版本，兩組裁決使用這份快照。執行期間對來源的編輯從下一輪起生效。 |
| `ctx/P*/`、`mapping.json` | 私有產案輸入、原稿或失敗紀錄，以及公開案號對照 |
| `adjudication/input/P*.anon.md` | 裁決器讀取的匿名案；內容為固定格式 JSON |
| `single/`、`cross/` | 各組的報告與權威評審紀錄；報告行號對應 JSONL |
| `outbox/report.json` | 完成後原子寫入的本機匯出紀錄，含比較結果及報告位置 |

每組裁決步數包含評分、硬性驗收及整合重驗。多取樣成本以同一生成序列的一案前綴與完整 N 案分開計數。合成步數只量測協定工作量。測試中的輸入污染、盲評污染、產案失敗及匯出失敗均可在暫存目錄重現。
