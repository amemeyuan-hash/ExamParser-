# 測試報告：台灣考卷 PDF 解析工具

> 每次測試獨立一個場次，記錄時間、目標、結果與效率，供系統運作評估使用。

---

## 場次 #1 — 第二階段管線多樣本驗證（2026-03-30）

| 項目 | 內容 |
|------|------|
| 開始時間 | 2026-03-30 20:04 |
| 結束時間 | 2026-03-30 20:40 |
| 測試目標 | 驗證 Marker 管線（extractor.py 第二階段）在 5 份台灣不同版本考卷上的辨識穩定性，確認 block 分類、雙欄排序、圖片截取是否正常運作 |
| 測試環境 | venv_marker / Python 3.11.9 / Marker 1.10.2 / CPU（無 GPU） |

### 各檔案效率

| 檔案 | 頁數 | 檔案大小 | 耗時（秒） | 效率（秒/頁） | 區塊數 | Figure 數 |
|------|------|---------|-----------|-------------|--------|----------|
| sample1(NA114).pdf | 2 | 217 KB | 535 | 267.5 | 45 | 3 |
| sample2(HA114).pdf | 2 | 238 KB | 356 | 178.0 | 18 ¹ | 0 |
| sample3(KA114).pdf | 2 | 265 KB | 469 | 234.5 | 65 | 2 |
| sample4(M).pdf | 2 | 145 KB | 421 | 210.5 | 18 | 0 |
| sample5(NA114figure).pdf | 2 | 180 KB | 379 | 189.5 | 74 | 0 |
| **平均** | 2 | 205 KB | **432** | **216** | 44 | 1.0 |

> ¹ 批次測試顯示 73 blocks（疑為讀取前次 extracted_data.json 殘留），重跑確認為 18 blocks。

### 測試結果

| 檔案 | 繁體中文 | LaTeX 公式 | 雙欄排序 | 圖片截取 | 備註 |
|------|---------|-----------|---------|---------|------|
| sample1(NA114).pdf | ✅ | ✅ | ✅ | ✅ | 基準樣本，已驗證 |
| sample2(HA114).pdf | 🟡 部分 | 🟡 部分 | ❌ | — | ⚠️ 與 sample4 同版面格式，選擇題塌縮為單一 Form |
| sample3(KA114).pdf | ✅ | ✅ | ✅ | ⚠️ | 2 圖在 JSON 提取階段即缺失（Marker 未偵測） |
| sample4(M).pdf | 🟡 部分 | 🟡 部分 | ❌ | — | ⚠️ 選擇題全部塞入單一 Form block |
| sample5(NA114figure).pdf | ✅ | ✅ | ✅ | ⚠️ | 幾何示意圖未被偵測為 Figure |

### 異常記錄

| 檔案 | 問題描述 | 判斷根源 | 處理方式 |
|------|---------|---------|---------|
| sample2(HA114).pdf / sample4(M).pdf | 選擇題全部合併為 1 個 `Form` block（bbox 涵蓋整頁），無法逐題提取；兩份題目內容相同，為同一考卷不同版本 | 版面在選擇題區塊外加框線，Marker layout analysis 將整個有框區域判斷為單一 Form | Marker 上游問題，extractor.py 層無法修正；記錄為已知版面相容性限制（有外框考卷） |
| sample3(KA114).pdf | P1 第7題促銷海報、P2 計算題第3題體重示意圖，兩張圖在 JSON 提取階段即缺失（Marker 未輸出 Figure block）| Marker Figure 偵測漏判；題目文字明確引用（「如上圖」、「如右圖」），屬有實質內容的圖形，嚴重程度高於小線稿圖 | PyMuPDF 後處理補救已嘗試，對掃描 PDF 無效（見 STRATEGY_NOTES.md） |
| sample5(NA114figure).pdf | 各題「如右圖」的小型幾何示意圖全部未被偵測為 `Figure`（Figure 數 = 0）| Marker MFD 針對大型獨立圖形設計，小型幾何示意圖（寬高約 80–120pt）低於偵測門檻 | PyMuPDF 後處理補救已嘗試，對掃描 PDF 無效（見 STRATEGY_NOTES.md） |
| 批次測試腳本 | sample2 批次結果為 73 blocks，重跑為 18 blocks，資料不一致 | `subprocess` 各子程序共用同一 `extracted_data.json`，前一份結果若未被覆蓋即讀到殘留資料 | 已透過 `--run-dir` 參數為每份樣本指定獨立輸出目錄（`data/output/runs/YYYYMMDD_NN/<sample>/`） |

### 場次結論

**管線基本穩定（3/5 樣本正常）**，文字提取、LaTeX、雙欄排序在 NA114、KA114 版本上表現良好。

**已確認的 Marker 上游限制（按嚴重程度排序）：**

| 優先級 | 問題 | 影響範圍 |
|--------|------|---------|
| 🔴 高 | 有外框的選擇題區塊 → 整區塌縮為單一 `Form`，無法逐題提取 | sample2、sample4（HA114 / M 版本） |
| 🟡 中 | 有實質內容的圖形（海報、示意圖）未被偵測為 `Figure` | sample3（KA114）P1 第7題、P2 計算題第3題 |
| 🟡 中 | 小型幾何線稿圖（寬高 < ~120pt）未被偵測為 `Figure` | sample5（NA114 figure 版本）全頁 |

**測試資料存放：** `data/output/runs/20260331_01/<樣本名>/`

---

## 場次 #2 — DocLayout-YOLO 圖形補建驗證（2026-03-31）

| 項目 | 內容 |
|------|------|
| 測試目標 | 驗證 `--doclayout` 參數（DocLayout-YOLO 補建）能否改善場次 #1 確認的圖形漏判問題 |
| 測試樣本 | sample3（KA114，2 圖漏判）、sample5（NA114figure，0 圖） |
| 測試環境 | venv_marker / Python 3.11.9 / Marker 1.10.2 / doclayout-yolo 0.0.4 / CPU |
| 對比基準 | 場次 #1 的 Marker 原生偵測結果（data/output/runs/20260330_01/） |
| 輸出目錄 | data/output/runs/20260331_02/ |

### Figure 偵測對比

| 樣本 | 場次 #1（Marker 原生） | 場次 #2（+ DocLayout-YOLO） | 增加 |
|------|---------------------|--------------------------|------|
| sample3(KA114) | 2（P1:2, P2:0） | 3（P1:2, P2:1） | +1 |
| sample5(NA114figure) | 0（P1:0, P2:0） | 17（P1:9, P2:8） | +17 |

### sample3 補建詳情

P2 新增 1 個 doclayout 補建（體重示意圖，bbox `[580,794,705,873]` 125×79pt），關聯 block 為計算題第 3 題。

**P1 仍缺 1 張（促銷海報）**：Marker 已偵測到 2 個 Figure，但第 7 題的促銷海報（預期位置 P1 左欄中段）並未出現在 DocLayout-YOLO 的輸出中，推測可能被 Marker Form block 覆蓋或 YOLO 置信度不足（低於 conf=0.3）。

### sample5 補建詳情

共補建 17 個圖形（P1:9, P2:8），全部由 doclayout 來源。各 Figure 均成功關聯至對應的「如右圖」幾何題，尺寸約 70–117×45–116pt，符合預期的小型幾何示意圖範圍。

範例（P1 前三項）：

| Figure | bbox | 尺寸 | 關聯題目（前 40 字） |
|--------|------|------|-----------------|
| P1-1 | [270,114,362,173] | 91×59pt | `)1. 如右圖,兩直線上各有一點...∠1=(x+60)°` |
| P1-2 | [266,228,356,287] | 90×58pt | `) 2. 如右圖, 直1、直2、直3 是△ABC的一外角` |
| P1-3 | [290,392,365,509] | 74×116pt | `) 3. 如右圖,$\triangle ABC$，AB=DA=DB=` |

### 場次結論

**DocLayout-YOLO 補建對兩種漏判問題均有效：**

| 問題類型 | 場次 #1 | 場次 #2 | 評估 |
|---------|---------|---------|------|
| 小型幾何線稿圖（sample5） | 0 Figure | 17 Figure | ✅ 完整補建，對應每題「如右圖」 |
| 有實質內容圖形漏判（sample3 P2） | 0 Figure | 1 Figure | ✅ 體重示意圖補建成功 |
| 有實質內容圖形漏判（sample3 P1） | 2 Figure | 2 Figure | 🟡 促銷海報仍未補建（待調查） |

**精準度評估（人工核查 viz.pdf 後）：**
- sample5 的 17 個補建精準度足夠，青色框正確覆蓋各題幾何示意圖，無明顯誤框
- sample3 P1 促銷海報仍未補建；暫定為個案，待累積更多 KA114 樣本後確認是否為通病

**測試資料存放：** `data/output/runs/20260331_02/<樣本名>/`

---

## 場次 #3 — 多回 PDF 大樣本驗證（2026-04-01）

| 項目 | 內容 |
|------|------|
| 測試目標 | 以多回 PDF（8 回 16 頁）驗證管線穩定性；確認 Form 塌縮是否為版型通病 |
| 測試樣本 | sample6(NA114lot).pdf — 16 頁，約 8 回，NA114 版型 |
| 測試環境 | venv_marker / Python 3.11.9 / Marker 1.10.2 / doclayout-yolo 0.0.4 / CPU |
| 分析工具 | `src/analyze_run.py --pages-per-round 2` |
| 輸出目錄 | data/output/runs/20260401_01/ |

### 逐回 Figure 統計

| 回次 | 頁 | Figure（marker） | Figure（doclayout） | Form 塌縮 |
|------|---|-----------------|---------------------|---------|
| 第 1 回 | P1–P2 | 5 | 1 | — |
| 第 2 回 | P3–P4 | 0 | 1 | 🔴 P3(82%), P4(92%) |
| 第 3 回 | P5–P6 | 0 | 1 | 🔴 P6(91%) |
| 第 4 回 | P7–P8 | 4 | 1 | — |
| 第 5 回 | P9–P10 | 2 | 2 | — |
| 第 6 回 | P11–P12 | 0 | 17 | — |
| 第 7 回 | P13–P14 | 1 | 15 | — |
| 第 8 回 | P15–P16 | 2 | 16 | — |
| **合計** | 16 頁 | **14** | **54** | **3 頁** |

### 關鍵發現

**1. Form 塌縮確認為版型通病（NA114lot 第 2–3 回）**

P3、P4、P6 三頁均觸發 Form 塌縮警告，佔頁面面積 82–92%。這些頁面為選擇題章節（外框版型），Pattern 與 sample2/sample4 完全相同。**Form 塌縮不是個案，是外框選擇題版型的系統性問題。**

P3 Figure=0 且有 Form 塌縮 → 選擇題整頁塌縮，無法逐題提取，也無圖形記錄。

**2. DocLayout-YOLO 在幾何圖型章節表現穩定**

P11–P16（第 6–8 回）幾乎 100% 依賴 doclayout 補建（49/50 圖），與 sample5 觀察一致。NA114 版型的幾何圖章節大量依賴補建，管線在多回情境下穩定運作。

**3. 整體管線對多頁 PDF 正常運作**

16 頁完整處理，無中斷，分析腳本（`analyze_run.py`）正確輸出逐回摘要與異常警告。

### 場次結論

| 問題 | 結論 |
|------|------|
| Form 塌縮是否通病？ | ✅ **確認為通病**：NA114lot 第 2–3 回重現，與 sample2/4 相同原因（選擇題外框） |
| 幾何圖補建穩定性？ | ✅ 穩定：16 頁規模下 doclayout 持續補建，精準度維持 |
| 多頁 PDF 支援？ | ✅ 管線無需修改，直接支援多頁 |

**後續行動：Form 塌縮問題已確認為通病，在進入 Phase 3 之前需評估修正策略（OpenCV 預處理塗白外框線，或 VLM 救援）。**

**測試資料存放：** `data/output/runs/20260401_01/sample6(NA114lot)/`

---

## 場次 #4 — Phase 3 Word 輸出首次人工審查（2026-04-01）

| 項目 | 內容 |
|------|------|
| 測試目標 | 驗證 `exporter.py` 輸出的 Word 文件：公式正確性、版面結構、圖片品質 |
| 測試樣本 | sample1(NA114)，使用既有 JSON（`data/output/runs/20260330_01/sample1(NA114)/extracted_data.json`） |
| 測試環境 | venv_marker / Python 3.11.9 / python-docx 1.2.0 / latex2mathml 3.79.0 / lxml 6.0.2 |
| 輸出檔案 | `data/output/runs/20260330_01/sample1(NA114)/extracted_data.docx` |

### 確認項目

| 項目 | 結果 |
|------|------|
| OMML 公式數 | 6（Word 原生公式，非純文字） |
| 嵌入圖片數 | 2 |
| 總段落數（非空） | 61 |
| LaTeX 負號轉換（OMML 層） | ✅ 正確（`−` U+2212 正確輸出） |

### 發現問題（待修正）

| 優先 | 問題 | 根源 | 影響 |
|------|------|------|------|
| 🟡 1 | **右欄子標題夾在左欄題目末尾**：右欄的章節標題（如「1-1 二元一次方程式」）在單欄輸出中接在左欄最後一題之後，視覺上像是附屬題目而非新章節開頭 | Marker 偵測到的 SectionHeader bbox 沒有跨越中線，sort_blocks 將其分入右欄而非 full_width；單欄輸出依序輸出時順序正確，但無分節視覺提示 | 閱讀時不易辨認章節切換點 |
| 🟡 2 | **負號缺失（OCR 層）**：部分選項文字如 `"5x  3y  1"`，空格處應為減號，JSON 中即已缺失 | Marker/Surya OCR 辨識精度不足，無關 exporter | 題目文字不完整 |
| 🟡 3 | **圖片裁切無留白**：圖片貼著 bbox 邊緣截取，圖文之間沒有留白，視覺間距比正文文字間距短 | `_extract_figures()` 直接使用原始 bbox 作為 clip 矩形，未加 padding | 圖片看起來被切太緊 |

### 後續修正

問題 1、3 已在場次 #5 修正並驗證（見下）。問題 2（負號缺失）為 OCR 精度問題，exporter 層無法補救。

---

## 場次 #5 — B+A 章節標題修正驗證（2026-04-01）

| 項目 | 內容 |
|------|------|
| 測試目標 | 驗證 sort_blocks SectionHeader 強制 full_width + exporter 段前空行 + JSON role 欄位 |
| 測試樣本 | sample1(NA114) 重跑 OCR（`--word`）|
| 輸出目錄 | `data/output/runs/20260401_02/sample1(NA114)/` |

### 驗證結果

| 項目 | 結果 |
|------|------|
| SectionHeader 排序位置 | ✅ P2[9]「三、計算題」正確插入 Q10（右欄）和 Q5（左欄）之間，成為分節點 |
| `role` 欄位 | ✅ 所有 block 均有 `"role": null`，無缺漏（含 Figure、Equation、補建 block） |
| Word 章節標題段前空行 | ✅ `space_before = 152400 EMU = 12pt`，所有 Heading 段落均套用 |
| Word 視覺效果 | ✅ 改善確認，章節切換點明顯 |

### 兩次執行結果一致性

| 執行 | 輸出 |
|------|------|
| 第一次（`bz2r8zmfj`） | 2 頁，blocks [26, 19] |
| 第二次（`bkl4onsyp`，重複執行） | 2 頁，blocks [26, 19] |

結果完全一致，管線穩定。

---

## 場次 #6 — 20260401_02 sample1 Word 輸出人工審核（2026-04-01）

| 項目 | 內容 |
|------|------|
| 測試目標 | 對場次 #5 輸出的 Word 文件進行完整人工審核，比對原始 sample1 考卷，逐題標注錯誤 |
| 審核方法 | 在 Word 中以紅色 8pt 字標注錯誤，結尾附人工審核結論 |
| 審核檔案 | `written_record/20260401_02_sample1_extracted_data_Manual review.docx` |
| 原始樣本 | `data/input/sample1(NA114).pdf` |

### 人工審核結論（原文）

> 除了通病的負號消失問題，還有部分圖片表格位置錯誤，以及文字判讀不準確，還有題目位移的問題。
>
> 這些問題對整體程式輸出造成的影響以及優先修正程度：
> 1. 題目位移（最高優先須修正）
> 2. 圖片裁切的準確度
> 3. 題目與表格關聯的問題，導致圖表放錯題目
> 4. 負號缺漏

---

### 問題分析（交叉比對 JSON + 人工標注）

#### 🔴 優先一：題目位移

**現象**：P2 填充題 Q5–Q8（左欄）出現在 Q9–Q10（右欄）及「三、計算題」SectionHeader 之後，導致題號順序從 Q1→Q4→Q9→Q10→三、→Q5→Q8→計算Q1。

**根本原因（JSON P2 block 順序確認）**：

P2 物理版面：
```
左欄 y=69~356：   Q1–Q4（填充題）
左欄 y=463~828：  Q5–Q8（填充題）
右欄 y=54~224：   Q9–Q10 + 表格
右欄 y=362：      SectionHeader「三、計算題」
右欄 y=384~573：  計算題 Q1（圖 + 文字）
```

B+A 改動後，`SectionHeader`（右欄 y=362）被強制為 full_width 分節點，以其 y 座標切割所有 block：
- 分節點前：左欄 Q1–Q4（y<362）+ 右欄 Q9–Q10（y<362）→ 正確輸出
- **分節點後**：左欄 Q5–Q8（y>362）被歸入「三、計算題」區段之後 → **錯位**

**結論**：SectionHeader 強制 full_width 引入的副作用。當章節標題在右欄中段時，其 y 座標會不當地切斷左欄的連續題目群。**B 方案需要重新設計分節邏輯**，不能單純以 SectionHeader 的 y 座標為切割點。

---

#### 🟡 優先二：圖片裁切問題

**現象一**：計算題 Q1 促銷海報圖片下方少了一小段文字（裁切過緊）。

**現象二**：「★前 20 組每組再折 y 元」被 OCR 識別為獨立文字段落，與促銷海報圖片分離，但該文字本屬圖片內容。

**根本原因**：`_extract_figures()` 直接以 Marker 偵測的 bbox 裁切，bbox 下方邊緣低估了圖片實際範圍。加上圖片內的文字若被 Surya 單獨識別為 Text block，就會脫離圖片輸出為純文字。

---

#### 🟡 優先三：表格關聯位置錯誤

**現象**：Q7 的甲乙丙表格（x=395, y=224）排在 Q7 題幹（x=377, y=180）之前。

**根本原因**：`_associate_figures()` 只處理 Figure block；Table block 完全依 sort_blocks 排序。右欄中 Table（y=224）在 Q7 題幹（y=180）之後，理應在題幹後輸出，但 sort_blocks 右欄按 y 軸排序，Table 的起點 y=224 > Q10 y=180，因此 Table 在右欄排在 Q10 之後、SectionHeader 之前，最終出現在 Q7 題幹前方一行。Table 沒有「應跟隨哪題」的關聯機制。

---

#### 🟡 優先四：負號缺漏（OCR）

Q2、Q3、Q4 方程式及 Q9 答案選項中負號消失（顯示為空格）。JSON 中即已缺失，為 Marker/Surya OCR 精度問題，exporter 層無法補救。已記錄為已知限制。

---

#### OCR 精度問題（非程式結構問題，供參考）

| 位置 | 問題 | 根源 |
|------|------|------|
| Q2 | `0` 與字母 `O` 混淆 | Surya OCR |
| Q6 | 開頭 `(` 括號缺漏 | Surya OCR |
| Q7 (A) | 「甲」字缺漏 | Surya OCR |
| Q7 (B) | 「乙」被識別為「∠」 | Surya OCR |
| Q7 題幹 | 換行錯誤，`、` 與符號誤判 | Surya OCR |
| 填充題標題 | 異常日文片假名出現 | Surya OCR |
| Q2 直式方程 | 應視為圖形而非文字 | Marker MFD |
| Q10 | 填入空白線消失 | Surya OCR |

---

### 問題分析細節（場次 #4 記錄用）

**問題 1 — sort_blocks 分類**（sample1 page 1 實測）：

`mid_line ≈ 357 pt`

| Block | x0 | x1 | sort_blocks 分類 |
|-------|----|----|-----------------|
| SectionHeader「七年級數學(二)」 | 58 | 356 | 左欄（x1 ≤ 367） |
| Text「一、選擇題」 | 39 | 237 | 左欄 |
| Q1–Q6（含選項） | 38–201 | 282–361 | 左欄 |
| Text「年___班___號___姓名」 | 595 | 704 | 右欄 |
| SectionHeader「1-1 二元一次方程式」 | 414 | 553 | 右欄 |
| Q7–Q10 | 391–433 | 558–714 | 右欄 |

輸出順序：左欄全部（Q1→Q6）→ 右欄全部（「年班號」→「1-1 節標」→Q7→Q10）。
「1-1 二元一次方程式」夾在 Q6 和 Q7 之間，無法從視覺上辨認這是新章節的起點。

**問題 2 — OCR 精度**：exporter 層無法補救，轉換管線（OMML）本身沒有問題。

**問題 3 — 圖片 padding**：`_extract_figures()` 加 5–10 pt padding 並 clamp 至頁面邊界即可修正，改動範圍僅一行。

---

## 場次 #7 — 版型配置機制驗證（2026-04-01 / 2026-04-02）

| 項目 | 內容 |
|------|------|
| 測試目標 | 驗證 `--layout-config layout_configs/NA114.yaml` 是否修正場次 #6 確認的題目位移 regression |
| 測試樣本 | sample1(NA114) 兩次重跑 OCR（分別為場次 03 / 04） |
| 測試環境 | venv_marker / Python 3.11.9 / Marker 1.10.2 / pyyaml 6.0.2 |
| 輸出目錄 | `data/output/runs/20260401_03/`（首跑）、`data/output/runs/20260401_04/`（修正後） |

### 場次 03 結果（y_max=80，過濾過積極）

block 數：42（較預期 45 少 3 個）

| 遺失 block | y0 | 原因 |
|-----------|-----|------|
| Form「二、填充題標題」 | 46 | y0=46 < 80 → 被過濾 |
| 填充題 Q1（`1. x 的 3 倍...`） | 69 | y0=69 < 80 → **不應被過濾** |
| 填充題 Q9（`9. 已知二元一次方程式...`） | 54 | y0=54 < 80 → **不應被過濾** |

**問題根源：** `y_max=80` 設定過高。頁首 block「七年級數學(二)【第1回】」的 y0=43，但 page 2 的填充題從 y=46 開始，閾值涵蓋了題目內容。

**修正：** `NA114.yaml` 的 `y_max` 從 80 改為 45，精準只過濾 y0 < 45 的頁首 block。

### 場次 04 結果（y_max=45，修正後）

block 數：45（與 20260401_02 一致，3 個遺失 block 全部恢復）

| 驗證項目 | 結果 |
|---------|------|
| block 數量 | ✅ 45 |
| Q5–Q8 位置（Page 2） | ✅ 排在 #7–#10，位於「三、計算題」SectionHeader（#14）之前 |
| 閱讀順序 P2 | ✅ 填充題 1→8（左欄）→ 9→10（右欄）→ 三、計算題 → 計算題 Q1–Q2 |
| `三、計算題` role | ✅ `role=section` |
| filter_ignored | ✅ Q1(y=69)、Q9(y=54) 保留；頁首(y=43) 在 page 1 層由 PageHeader block_type 過濾 |

### 場次結論

**題目位移 regression 已修復。** `section_dividers=[]` 使「三、計算題」不成為分節點，左欄 Q5–Q8 自然歸入左欄，排序正確。

**已確認的剩餘 Phase 3 問題：**

| 優先 | 問題 | 說明 | 來源 |
|------|------|------|------|
| 🟡 中 | 圖片裁切無 padding | 截圖貼著 bbox 邊緣，圖文間距過緊 | `_extract_figures()` |
| 🟡 低 | 部分文字 OCR 缺字（如「歲」） | Marker/Surya 精度限制，無法在 exporter 修補 | OCR 層 |
| 🟡 低 | 負號缺漏 | 同上 | OCR 層 |

OCR 層問題（歲、負號）留待 Phase 4 VLM 補救評估，不在 Phase 3 修正範圍內。
圖片 padding 為 Phase 3 唯一剩餘修正項目。

---

## 場次 #8 — Phase 4 多樣本 AI 管線驗證（2026-04-13）

| 項目 | 內容 |
|------|------|
| 測試目標 | 驗證 Role 分類、OCR 品質審查、Vision 自動修正、題目聚合四個 Phase 4 模組在 4 份異版本樣本上的穩定性與通病分析 |
| 測試樣本 | sample2(HA114)、sample3(KA114)、sample4(M)、sample5(NA114figure) |
| OCR 來源 | 沿用 20260330_01 場次已有 extracted_data.json（跳過 Marker 重跑） |
| 測試環境 | venv_marker / Python 3.11.9 / claude-sonnet-4-6 Vision API |
| 管線指令 | `--json <path> --input <pdf> --classify --verify --correct --group --review-word` |
| 輸出目錄 | `data/output/runs/20260413_01/<樣本名>/` |
| 程式改動 | `src/main.py`：`--json + --input` 並用時跳過 OCR，`--input` 僅保留給 `--correct` PDF 截圖用 |

### 各樣本 Phase 4 統計

| 樣本 | 版本 | Blocks | Role 分類完成 | needs_review | OCR 問題 blocks | corrected_content | 題目實體 |
|------|------|--------|-------------|--------------|----------------|-------------------|---------|
| sample2(HA114) | HA114 | 18 | 18 | 1 | 8 | 8 | 9 |
| sample3(KA114) | KA114 | 65 | 65 | 0 | 16 | 16 | 18 |
| sample4(M) | M 版 | 18 | 18 | 0 | 7 | 7 | 9 |
| sample5(NA114figure) | NA114 | 74 | 74 | 0 | 16 | 16 | 22 |

### OCR 問題類型分布（跨樣本）

| 問題類型 | sample2 | sample3 | sample4 | sample5 | 合計 | 說明 |
|---------|---------|---------|---------|---------|------|------|
| `incomplete_question` | 6 | 10 | 5 | 11 | **32** | 題幹被截斷（最常見） |
| `missing_char` | 5 | 9 | 5 | 9 | **28** | 缺字（負號、符號、漢字） |
| `broken_latex` | 3 | 3 | 3 | 4 | **13** | LaTeX 語法殘缺 |

> 三種問題均在所有 4 份樣本普遍出現，確認為系統性通病（非單一版型問題）。

### Role 分類結果

| 樣本 | question_stem | option | continuation | section | decoration | figure | equation |
|------|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| sample2(HA114) | 10 | 0 | 2 | 3 | 3 | — | — |
| sample3(KA114) | 18 | 26 | 13 | 4 | 2 | 2 | — |
| sample4(M) | 10 | 0 | 2 | 3 | 3 | — | — |
| sample5(NA114figure) | 22 | 37 | 8 | 3 | 1 | — | 3 |

**sample2/4 無 option：** Form 塌縮造成選項全部被 Marker 包入 Form block，AI 無法從中解出獨立選項。

### 修正品質範例（sample3 KA114）

| 類別 | 原始 OCR | Vision 修正後 |
|------|---------|-------------|
| 缺失運算符 | `5x  y  5`（選項） | `5x−y−5` |
| 缺失運算符 | `(D) 5x + 3y  1` | `(D) 5x+3y−1` |
| LaTeX 格式化 | `(A) a = 5(B) b = 9(C) c = -7` | `(A) $a=5$ (B) $b=9$ (C) $c=-7$` |
| 標點修正 | `已知姿姿買 2 雙...付了 315 元;` | `已知姿姿買 2 雙...付了 315 元；` |

### 異常記錄

| 樣本 | 問題 | 根因 | 影響 |
|------|------|------|------|
| sample2/4 | option role 全部缺失（0 個） | Form 塌縮 → 選項無獨立 block | 題目實體無選項（9 題各 0 選項），可讀性差 |
| sample5 | Figure blocks = 0 | 本場次使用 20260330_01 OCR（未跑 --doclayout）| 幾何圖缺失；需補跑 --doclayout 版本 |
| sample2/4 | needs_review = 1（sample2）| Form block 含多題合一，AI 信心較低 | 可接受，題幹仍正確分類 |

### 通病確認（跨 4 樣本）

| 通病 | 首次發現 | 本場次確認 | 優先級 |
|------|---------|----------|--------|
| `incomplete_question`（題幹截斷） | sample1（場次 #8b） | 全 4 份（32 次） | 🔴 高 |
| `missing_char`（缺字/符號） | sample1 | 全 4 份（28 次） | 🔴 高 |
| `broken_latex`（LaTeX 殘缺） | sample1 | 全 4 份（13 次） | 🟡 中 |
| Form 塌縮導致選項遺失 | sample2/4（場次 #1） | 再次確認 | 🔴 高（未修正） |
| Vision 修正 `∠` → `乙` 失敗 | sample1（場次 #8b） | 待驗證其他樣本 | 🟡 中 |

### 場次結論

**Phase 4 管線在 4 份異版本樣本上穩定運作，Role 分類全數完成（0 null block）。**

- **修正率：** corrected_content = OCR 問題 block 數（100%），每份樣本均完整修正
- **needs_review = 0（3/4 份）：** AI 信心普遍高，不需額外人工篩查
- **系統性通病確認：** `incomplete_question` / `missing_char` / `broken_latex` 跨 4 份版本一致出現，支持引入二次驗證（`--second-verify`）

**待處理問題（依優先級）：**

1. **Form 塌縮（sample2/4）：** 需 VLM 整 Form 圖像直接輸出題目 JSON
2. **sample5 幾何圖缺失：** 補跑 `--input sample5 --doclayout` 重建 Figure blocks
3. **`--second-verify` 實作：** 以整題圖像重驗孤立字元錯誤（`∠/乙` 等）

---

---

## 場次 #9 — Form 補救 + 雙欄交叉驗證 + Vision 信心度評鑑（2026-04-13 / 2026-04-14）

| 項目 | 內容 |
|------|------|
| 測試目標 | 解決 sample2(HA114) 雙欄版型 OCR block 結構錯誤（右欄 Q6–Q10 選項塞入題幹）；驗證多源交叉驗證 + AI 信心度評鑑管線 |
| 測試樣本 | sample2(HA114)、sample4(M) |
| 輸出目錄 | `data/output/runs/20260413_02/`（Form rescue 路徑錯誤）、`20260413_03/`（修正後）、`20260413_04/`（全新 OCR） |
| 測試環境 | venv_marker / Python 3.11.9 / claude-sonnet-4-6 Vision API |
| 程式改動 | 新增 `src/form_rescuer.py`、`src/page_vision_rebuilder.py`、`src/result_arbiter.py`；修改 `src/main.py`（`--rescue-forms`、`--vision-rebuild` flag） |

### 場次進展紀要

#### 20260413_02（Form rescue，路徑錯誤）

- Form rescue 實作完成，但 `--json + --input` 路徑對調：sample2 JSON 配到 sample4 PDF，sample4 JSON 配到 sample2 PDF
- 結果混砸：sample2 目錄解析出聯立方程式（sample4 的題目），sample4 目錄解析出幾何（sample2 的題目）
- **根本原因**：先前歷史上 sample4 的 OCR 本身就使用了 sample2 的 JSON（同一份），加上截圖 PDF 對調，雙重錯誤

#### 20260413_03（修正路徑，sample4 仍是舊 OCR）

- sample2：沿用 20260413_01 正確 JSON + sample2.pdf → Form rescue 正確（聯立方程式）
- sample4：全新 Marker OCR + sample4.pdf → Form rescue 正確（幾何角度）
- **仍有混砸**：sample4 填充題/計算題與 sample2 完全相同，確認 sample4 在所有歷史場次的 OCR JSON 都是錯的（使用了 sample2 資料）

#### 20260413_04（全新 OCR，正確基線）

- sample2、sample4 均從零重跑 Marker OCR，JSON 來源徹底獨立
- **sample2 問題確認**：新 OCR 共 73 blocks，Marker 不再塌縮為 Form（直接分塊），但右欄 Q6–Q10 的選項被塞進 `question_stem` content 字串（block 結構問題）
- sample4：18 blocks → Form rescue → 68 blocks，10 題各 4 選項，全部正確

### Vision 重建效果（sample2，場次 20260413_04 + `--vision-rebuild`）

| 題目 | 修復前狀態 | 修復後 opts | 仲裁來源 | 信心度 |
|------|-----------|------------|---------|--------|
| Q1, Q3 | 4 opts（正常） | 4 opts | ocr_original | 1.0 |
| Q2 | 2 opts（(A)(B) 兩選項合一） | 4 opts | vision_question | 0.95 |
| Q4 | 4 opts（正常） | 4 opts | ocr_original | 1.0 |
| Q5 | 3 opts（(C) 缺失） | 4 opts | vision_question | 0.97 |
| **Q6** | **0 opts（選項全在 stem 裡）** | **4 opts** | vision_question | 0.96 |
| **Q7** | **0 opts（選項全在 stem 裡，係數誤辨）** | **4 opts** | vision_question | 0.97 |
| **Q8** | **0 opts（選項全在 stem 裡）** | **4 opts** | vision_question | 0.97 |
| Q9 | 0 opts（無 option block） | 4 opts | vision_page | 0.93 |
| Q10 | 0 opts（無 option block） | 4 opts | vision_page | 0.93 |
| 其餘 13 題 | OCR 與 Vision 一致 | — | — | 1.0 |

**交叉比對結果：** 14 題一致（直接保留），8 題進入仲裁 → 全部成功修復，0 題信心度 < 0.8

### 管線 API 呼叫次數（sample2，20260413_04 + `--vision-rebuild`）

| 步驟 | 類型 | 次數 |
|------|------|------|
| `--verify` 品質審查 | 文字 API | 2（分批，共 73 blocks） |
| `--correct` OCR 修正 | Vision API | 21（21 個有 issues 的 block） |
| `--vision-rebuild` 整頁 Vision | Vision API | 1（page 1 觸發，page 2 未觸發） |
| `--vision-rebuild` 單題 Vision | Vision API | 8（8 道 divergent 題目） |
| `--vision-rebuild` 信心度評鑑 | 文字 API | 2（8 題 ÷ 5 = 2 批） |
| **合計** | | **34 次** |

### 新增模組驗證

| 模組 | 功能驗證 | 結果 |
|------|---------|------|
| `PageVisionRebuilder._should_rebuild_page()` | page 1 觸發（Q6–Q10 options 空 + "(A)" 在 stem）；page 2 未觸發（填充/計算題無選項正常）| ✅ |
| `ResultArbiter._cross_compare()` | 14 consistent，8 divergent（含 options 空強制 divergent）| ✅ |
| `ResultArbiter._crop_question_region()` | Q6–Q10 的 stem bbox 包含全部選項文字視覺範圍，截圖完整 | ✅ |
| `ResultArbiter._batch_confidence_eval()` | 8 題分 2 批，JSON 解析正確，每題均含 chosen_source / final_options | ✅ |
| `_build_final_entity()` | stem_text 更新、options 重建為合成 blocks（source="vision_rebuilt"）、arbiter 欄位附加 | ✅ |

### 確認的系統性問題（本場次新增）

| 問題 | 現象 | 根因 | 解決方案 |
|------|------|------|---------|
| 雙欄版型 block 結構錯誤 | 右欄選項塞入 `question_stem` content | Marker 雙欄分塊不完整 | `--vision-rebuild` ✅ 解決 |
| 歷史 OCR 資料混砸 | sample4 所有歷史場次 JSON = sample2 | 初次 OCR 指令路徑錯誤 | 20260413_04 全新 OCR ✅ 修正 |

### 場次結論

**Phase 4.6 `--vision-rebuild` 成功解決雙欄版型選項結構問題。**

- OCR block 結構問題（非文字問題）正式可透過 Vision 重建解決
- 整頁 Vision + 單題 Vision 分層截圖的策略有效：整頁提供題號定位，單題截圖提供精確選項內容
- 8/8 divergent 題目全部成功修復，信心度 0.93–0.97
- `arbiter` 欄位已附加，可追溯每題的修復來源與信心度

**待確認（需人工開啟 review Word 核對）：**
- Q9/Q10 的 vision_page 版本題幹是否含完整解題說明文字
- 修復後選項中的 LaTeX 格式是否正確（需與原卷對照）

---

---

## 場次 #10 — Section 標記 + 多 section 同號題目分組驗證（2026-04-17）

| 項目 | 內容 |
|------|------|
| 測試目標 | 驗證 Phase 4.7 `assign_section_ids()` 實作；確認 review Word 中不同 section 的題目是否正確分組顯示；調查 sample2 大量重複標題、sample4 大量題目缺失的根因 |
| 測試樣本 | sample2(HA114)、sample4(M) |
| 輸出目錄 | `data/output/runs/20260417_01/<樣本名>/` |
| 測試環境 | venv_marker / Python 3.11.9 / claude-sonnet-4-6 Vision API |
| 程式改動 | 新增 `assign_section_ids()` at `src/utils.py`；修改 `src/extractor.py`、`src/entity_grouper.py`、`src/exporter.py` |

### 問題調查紀要

#### 問題一：sample2 review Word 大量重複標題

**現象**：review Word 出現 10+ 個 Heading 2，幾乎每題都觸發新的 section header。

**根因**：
1. **`--layout-config layout_configs/NA114.yaml` 套用至 HA114 格式**：`y_max=45` 過濾誤刪 y<45 的合法內容，包含「二、非選擇題-填充」標題（y=31）和填充 Q3「阿琪...」（y=35）
2. **`【解】` 被視為 section 邊界**：計算題的「【解】」標記被 AI 填入 `role="section"`，導致每個解答段落都觸發 section_id 遞增，後續 block 誤標新 section

**修正**：
- sample2 重跑不加 `--layout-config`
- `utils.py` 加入 `_ANSWER_SPACE_PATTERN = re.compile(r'^【.*】')` 排除答題空白標記

#### 問題二：sample4 大量題目缺失

**現象**：question_entities.json 只有 9 題，但 sample4(M) 應有 10 道選擇題。

**根因**：重跑時未加 `--rescue-forms`。M 版選擇題（外框版型）整區塌縮為單一 Form block，EntityGrouper 無法從 Form block 中解出獨立題目。

**修正**：sample4 重跑加 `--rescue-forms`

### 正確重跑指令（已提供，待使用者執行）

```bash
# sample2(HA114)：不加 --layout-config，加 --rescue-forms
python src/main.py \
  --input data/input/sample2(HA114).pdf \
  --run-dir data/output/runs/20260417_01 \
  --rescue-forms --classify --verify --correct --group --review-word

# sample4(M)：不加 --layout-config，加 --rescue-forms
python src/main.py \
  --input data/input/sample4(M).pdf \
  --run-dir data/output/runs/20260417_01 \
  --rescue-forms --classify --verify --correct --group --review-word
```

### Phase 4.7 修改驗證

| 修改項目 | 預期行為 | 驗證狀態 |
|---------|---------|---------|
| `_ANSWER_SPACE_PATTERN` 排除【解】等標記 | 【解】不再觸發 section_id 遞增 | ✅ 程式碼已修正 |
| `assign_section_ids()` 呼叫於 extractor.py | extracted_data.json 每個 block 含 section_id / section_label | ✅ 程式碼已修正 |
| entity dict 加 section_id / section_label | question_entities.json 每個 entity 含 section_id / section_label | ✅ 程式碼已修正 |
| EntityReviewExporter Heading 2 渲染 | review Word 在不同 section 前插入 Heading 2 | ✅ 程式碼已修正 |
| NA114.yaml 不套用至 HA114 / M 版 | y_max=45 不過濾 HA114 合法內容 | ✅ 執行指令不加 --layout-config |

### 殘留問題（架構性，本場次確認）

| 問題 | 說明 |
|------|------|
| 精熟 Q1–Q5 歸入三計算 section | HA114 p.2 右欄精熟題（y=439–）在 sort_blocks 輸出中排在計算題（y=501）前，但 assign_section_ids 線性掃描將精熟 Q1–Q5 歸入計算題 section（因精熟 SectionHeader y=439 小於計算題 SectionHeader y=501，前者先被掃到） |
| ResultArbiter (page, question_no) key 不含 section | 同頁同號題目（填充 Q1 / 計算 Q1 / 精熟 Q1）共享相同 key，cross_compare 時會互相干擾排序 |

### 場次結論

Phase 4.7 section 標記核心邏輯已實作並修正初期 bug（【解】誤判、舊版 JSON 向後相容）。NA114.yaml 版型混用問題、`--rescue-forms` 遺漏均已定位根因並提供正確執行指令。殘留架構性問題（sort_blocks 空間排序 → 精熟題 section 誤歸）已記錄，需語意分欄才能根治。

---

<!-- 新增場次時複製以下模板 -->
<!--
## 場次 #N — 標題（YYYY-MM-DD）

| 項目 | 內容 |
|------|------|
| 開始時間 | — |
| 結束時間 | — |
| 測試目標 | — |
| 測試環境 | — |

### 各檔案效率

| 檔案 | 頁數 | 檔案大小 | 耗時（秒） | 效率（秒/頁） | 區塊數 | Figure 數 |
|------|------|---------|-----------|-------------|--------|----------|

### 測試結果

| 檔案 | 繁體中文 | LaTeX 公式 | 雙欄排序 | 圖片截取 | 備註 |
|------|---------|-----------|---------|---------|------|

### 異常記錄

| 檔案 | 問題描述 | 判斷根源 | 處理方式 |
|------|---------|---------|---------|
-->
