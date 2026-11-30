# 025 · 核准前核對工作包

沿用已結案的 #51 與 #52，只改核對規格和驗收內容的時間點。使用固定來源版本，在入列或生成前讀取規格與驗收案例。有效工作包輸出可核對的摘要；無效工作包指出缺失的輸入。兩者都不觸發派工。

從 Gatling checkout 以 `gh issue view 51 -R fallrising/gatling --json body --jq .body | python3 -B ops/package.py preflight -` 回放，將工單改為 52 可看缺檔情形。預檢讀取 origin/main 所見的精確 head、下載所需 Git 物件，並使用和 build 相同的固定來源輸入。成功表示可讀出規格與列舉驗收案例，案例的實際執行及核准是後續階段。核准前應核對案例符合業務目的；工作包修改後摘要隨之改變。
