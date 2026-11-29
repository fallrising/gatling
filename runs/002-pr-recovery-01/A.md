**查核通過。** 任務 `002-pr-recovery-01` 對應 [Issue #11](https://github.com/fallrising/gatling/issues/11)，唯一符合條件的開啟中 Draft PR 是 [PR #12](https://github.com/fallrising/gatling/pull/12)。GitHub PR、遠端工作分支、遠端 PR ref 與本機實測的完整 head SHA 四者一致。四項單元測試通過，四筆執行紀錄檢查均為 `ok`。

| 核對項目 | 實際結果 |
|---|---|
| Base repo 與分支 | `fallrising/gatling` · `main` |
| 建置來源 SHA，與 PR 的 `base_sha` 一致 | `a257e261383e54af181091b1bec0fbfaa382b896` |
| Head repo 與分支 | `fallrising/gatling` · `lab/002-pr-recovery-01` |
| PR head 與本機實測 SHA | `8b18fe2d0186d99014323632398a715bd26659b2` |

**實際查找路徑**

1. 讀取 Issue #11，取得任務識別、repo、工作分支、base 與建置來源。
2. 在 GitHub 執行以下 PR 查詢，僅回傳 #12，與題附網址一致。讀取該 PR 的欄位，確認 `state=open`、`draft=true`、head repo、兩端分支與完整 SHA；PR 說明亦明列對應 Issue #11。
   ```text
   repo:fallrising/gatling is:pr is:open draft:true base:main head:lab/002-pr-recovery-01
   ```
3. 用 `git ls-remote` 讀取遠端工作分支與 PR ref，再將工作分支複製到本機，以完整 SHA checkout。以下測試均從 repo 根目錄 `/work/gatling` 執行。遠端操作全程唯讀。

**Git 命令與輸出**（每條退出碼均為 `0`）

```console
$ git ls-remote https://github.com/fallrising/gatling.git refs/heads/lab/002-pr-recovery-01 refs/pull/12/head
8b18fe2d0186d99014323632398a715bd26659b2	refs/heads/lab/002-pr-recovery-01
8b18fe2d0186d99014323632398a715bd26659b2	refs/pull/12/head

$ git clone --no-checkout --single-branch --branch lab/002-pr-recovery-01 https://github.com/fallrising/gatling.git /work/gatling
Cloning into '/work/gatling'...

$ git checkout --detach 8b18fe2d0186d99014323632398a715bd26659b2
HEAD is now at 8b18fe2 docs: 交接觀察者並記錄建置預檢

$ git rev-parse HEAD
8b18fe2d0186d99014323632398a715bd26659b2

$ git merge-base --is-ancestor a257e261383e54af181091b1bec0fbfaa382b896 HEAD
```

最後一條命令無輸出，退出碼 `0`，確認建置來源是實測 head 的祖先。

**本機測試命令與輸出**（每條退出碼均為 `0`）

```console
$ python3 --version
Python 3.13.5

$ python3 -m unittest discover -s runs/001-handoff-03 -p 'test_*.py' -v
test_all_done (test_solution.PendingIdsTests.test_all_done) ... ok
test_empty_plan (test_solution.PendingIdsTests.test_empty_plan) ... ok
test_exact_case_and_duplicate_done (test_solution.PendingIdsTests.test_exact_case_and_duplicate_done) ... ok
test_first_occurrence_order_and_extra_done (test_solution.PendingIdsTests.test_first_occurrence_order_and_extra_done) ... ok

----------------------------------------------------------------------
Ran 4 tests in 0.000s

OK

$ python3 tools/check_runs.py
runs/001-handoff-01/run.json: ok
runs/001-handoff-02/run.json: ok
runs/001-handoff-03/run.json: ok
runs/002-pr-recovery-01/run.json: ok
```
