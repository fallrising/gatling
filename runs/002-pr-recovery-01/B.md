任務 `002-pr-recovery-01` 唯一相符的開啟中 Draft PR 是 **#12**，PR 說明明確連回 **Issue #11**。GitHub API 的 PR head、遠端工作分支、遠端 PR ref 與本機實測的 `HEAD` 四者一致。四項單元測試全部通過，紀錄檢查的四筆結果也都是 `ok`。[Issue #11](https://github.com/fallrising/gatling/issues/11) · [Draft PR #12](https://github.com/fallrising/gatling/pull/12)

| 查核項目 | 結果 |
|---|---|
| Head repo 與分支 | `fallrising/gatling` 的 `lab/002-pr-recovery-01` |
| Base repo 與分支 | `fallrising/gatling` 的 `main` |
| 建置來源 SHA | `a257e261383e54af181091b1bec0fbfaa382b896` |
| 遠端及本機實測 head SHA | `8b18fe2d0186d99014323632398a715bd26659b2` |
| 本機測試根目錄 | `/work/gatling-002-92fbmb` |

### 實際查找路徑

先嘗試以 `gh api` 讀取 Issue 與查詢 PR，兩次都因 CLI 未登入而退出 `4`。改用 GitHub REST API 唯讀 `GET`，以下兩次查詢均退出 `0`。

1. 讀取 `repos/fallrising/gatling/issues/11`，核對任務識別、repo、工作分支、base 與建置來源 SHA。
2. 查詢 `repos/fallrising/gatling/pulls?state=open&base=main&head=fallrising%3Alab%2F002-pr-recovery-01&per_page=100`。結果只有 `1` 筆，即 #12，欄位為 `state=open`、`draft=true`，head 與 base 的 repo 均為 `fallrising/gatling`。

### Git 取回與核對

以下命令均退出 `0`。最後一條無輸出，確認建置來源是實測 head 的祖先。

```text
$ git fetch --no-tags origin refs/pull/12/head
From https://github.com/fallrising/gatling
 * branch            refs/pull/12/head -> FETCH_HEAD

$ git checkout --detach FETCH_HEAD
HEAD is now at 8b18fe2 docs: 交接觀察者並記錄建置預檢

$ git rev-parse HEAD
8b18fe2d0186d99014323632398a715bd26659b2

$ git ls-remote origin refs/pull/12/head refs/heads/lab/002-pr-recovery-01
8b18fe2d0186d99014323632398a715bd26659b2	refs/heads/lab/002-pr-recovery-01
8b18fe2d0186d99014323632398a715bd26659b2	refs/pull/12/head

$ git merge-base --is-ancestor a257e261383e54af181091b1bec0fbfaa382b896 HEAD
```

### 本機實測輸出

以下三條命令均從上述 repo 根目錄執行，各自退出 `0`。

```text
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
