# 使用手冊｜對同一組快取策略做盲評

如果你想知道高分設計是否真的滿足相容性要求，可以重跑這個固定案例。三份提案都要決定寫入快取後如何處理線上讀取、離線讀取及來源成本。規則在 `spec.md`，提案由本機 fixture 產生，單評與雙評使用同一份匿名候選清單。準備 Python 3，本次使用 Python 3.12.3，不需模型帳戶。

## 重現裁決

在 Gatling 根目錄執行。保留 `--seed 4` 可對照以下公開案號。指定的 `run` 子目錄必須尚未存在。

```sh
lab=plans/orchestration-designs/03-ensemble
trial=$(mktemp -d)
python3 -B "$lab/ensemble.py" "$trial/run" --seed 4
cat "$trial/run/cross/report.md"
python3 -B -m unittest discover -s "$lab"
```

單評應選 **P1**，花 18 個合成裁決步數；雙評選 **P2**，花 30 步。雙評報告中的 P3 得到最高分 12 分，但寫後的線上讀取仍回傳 v1，應為 v2，因此失去資格。P2 得 9 分並通過硬性檢查。將 P1 的離線策略移植到 P2 時又讀到過期 v1，收據的 `accepted=false` 表示保留 P2 的原始策略。11 項專測通過。

## 資料怎麼流動

私有提案、匿名裁決輸入與身份對照表由不同路徑保存。輸出報告記錄硬性相容檢查及移植結果。[資料流圖](DATA-FLOW.md)

## 遇到落選或待決

從 `cross/report.md` 指定的行號到 `cross/review-log.jsonl` 查硬性條件、觀測值與風險。兩案同列最高合格分或合格案少於兩份時，裁決記為 `PENDING`。輸入污染或身分資訊混入匿名目錄時，應保留該次資料定位原因，修正來源後用新目錄重跑。若分享材料給評審，只提供匿名候選和該輪規格。

此案例以合作式本機替身檢查資料邊界。另一次真模型單評及雙評各命中 3/3 題，範圍限該三題；跨程序權限隔離與共用 scheduler 的獨立派工另需實測。[真模型對照](../../../runs/03-ensemble-model-review/) · [設計](SDD.md)

## 業務邏輯與程式審查

- **Claude Code Opus 5.5** 核對硬性相容檢查會先淘汰違約案。少於兩份合格候選時，`adjudicate` 按規格保留 `PENDING`。另將評審步數上限設為 1，重現 `Budget.spend` 拋錯，該組沒有報告或匯出收據。應分別記錄預算用盡與已完成的待決裁決。
- **agy Neon** 指出只有兩個槽位時，知道產案順序的評審可能推回作者。`anonymize` 若洗出原序就輪轉一次；我們以八組 seed 重跑，兩案一律互換。分享資料前應同時保密來源槽位，這個模式未提供強匿名保證。

本節核對的程式版本為 [6688cd6](https://github.com/fallrising/gatling/tree/6688cd6cc8b9fee2f1eef0f237fda18d82e6c039/plans/orchestration-designs/03-ensemble)。
