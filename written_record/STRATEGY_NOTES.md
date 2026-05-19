# 策略筆記：圖形偵測改善方向評估

> **狀態更新（2026-04-01）：** 小型幾何圖漏判已由 DocLayout-YOLO 補建解決（Phase 2 結案）。Form 塌縮確認為通病（sample2/4/6 均重現），為 Phase 3 前的優先評估項目。

---

## 一、Marker 參數調整評估（2026-03-31）

### 結論：參數調整對三個問題的改善空間極小

| 問題 | 可用參數 | 評估 |
|------|---------|------|
| Form 塌縮（sample2/4） | `block_relabel_str Form:Picture:0.5` | ❌ 只換標籤，內容仍塌縮 |
| 圖形未偵測（sample3） | `lowres_image_dpi` 提高 | 🟡 略有機會，但框線內圖形官方標注不支援 |
| 小型幾何圖（sample5） | Surya `DETECTOR_TEXT_THRESHOLD` | ❌ 作用在文字偵測，無關圖形 |

根本原因：三個問題都是 Surya layout model 的模型層限制，沒有設定參數可控制（官方 issue #405 為開放問題）。

### PyMuPDF 後處理補救（可行路線）

| 優先 | 問題 | 方法 | 複雜度 |
|------|------|------|--------|
| 1 | 圖形未偵測（有實質內容） | `page.get_images()` 補建 Figure block | 低 |
| 2 | 小型幾何圖 | `page.get_drawings()` 取外接矩形 + 過濾裝飾線 | 中 |
| 3 | Form 塌縮 | 偵測異常大 Form → fallback `get_text("dict")` | 高 |

---

## 二、PyMuPDF `get_images()` 補建實測（2026-03-31）

**問題：** `page.get_images()` 在掃描 PDF 上取到的是整頁掃描底圖（bbox = 整頁大小），而非題目插圖。原因：掃描考卷的整頁內容本來就是一張點陣圖，Marker 偵測到的 Figure 是 Surya layout model 在這張大圖上劃出的子區域，不是獨立 image object。

**修正：** 加入 `MAX_PAGE_RATIO = 0.8` 過濾，排除面積超過頁面 80% 的圖片。過濾後 `get_images()` 對掃描 PDF 補建結果為 0，符合預期。

**結論：** `get_images()` 補建路線僅對數位原生 PDF（圖片是真正嵌入的 image object）有效，對掃描 PDF 無效。

---

## 三、PyMuPDF `get_drawings()` 補建實測（2026-03-31）

**問題：** `page.get_drawings()` 在掃描 PDF 上回傳空列表（0 條路徑）。原因與 `get_images()` 相同：掃描 PDF 的所有內容（含框線）都是掃描進點陣圖的像素，PDF 本身沒有任何向量路徑。

**實測數據：**
- sample3（KA114）：images=1（全頁底圖）、drawings=0
- sample5（NA114figure）：images=1（全頁底圖）、drawings=0

**根本限制確認：**

| 方法 | 數位原生 PDF | 掃描 PDF |
|------|------------|---------|
| `get_images()` | ✅ 可取出嵌入圖片 | ❌ 只有全頁底圖 |
| `get_drawings()` | ✅ 可取出向量路徑 | ❌ 無向量路徑 |
| Surya layout model | ✅ | 🟡 部分偵測，有漏判 |

**結論：** 對掃描 PDF，PyMuPDF 後處理補救兩條路線均無效。圖形偵測的精度完全取決於 Marker/Surya 的 layout model 表現。補建邏輯仍保留在 `extractor.py` 中（對數位原生 PDF 有效），對掃描考卷輸出 0 補建結果屬預期行為。

**已評估的後續方向：**
1. 接受目前 Marker 偵測能力作為已知限制，進入 Word 輸出階段
2. 改用 Surya 的 layout 模型直接對掃描頁面圖做二次偵測（需要研究 Surya API）

---

## 四、版型模板過濾策略（待評估）

### 核心假設

台灣考卷每個出版社版本（NA114、HA114、KA114 等）有固定版型，同版本大量試卷（10–20 張）的頁面結構高度相似：
- 頁首區域（校名、班級、姓名欄）位置固定
- 題型區段標題（選擇題、填充題、計算題）位置固定
- 裝飾框線、Logo、評分說明等非題目內容位置固定

### 策略構想：樣本群相似性篩選 → 版型模板

**流程：**
```
同版本 N 張考卷（10–20 份）
    ↓
對每張跑 Marker 提取，取得所有 block 的 bbox
    ↓
在 N 份中統計「同位置出現頻率」高的 block
（例：某區域 bbox 在 15/20 份都出現 → 固定版型元素）
    ↓
建立版型模板：記錄固定區域 bbox（含容許誤差範圍）
    ↓
正式提取時，過濾掉命中模板的 block → 僅保留「題目內容」
```

### 潛在效益

| 問題 | 可改善項目 |
|------|-----------|
| Form 塌縮 | 若固定框線是版型元素，可事先知道「此版型在這個位置有框」，針對性做 fallback 處理 |
| 固定裝飾圖形 | 頁首 Logo、評分說明框等非題目圖形可過濾，降低 Figure 誤關聯 |
| 頁首/頁尾文字 | Marker 的 PageHeader/PageFooter 過濾已涵蓋部分，版型模板可更精確 |

### 需要解決的問題

1. **樣本取得**：每版型需要 10–20 份同版本考卷，目前手邊只有 1–2 份
2. **bbox 相似性定義**：考卷掃描有輕微歪斜、縮放，bbox 需要容許誤差（建議 ±5%）
3. **版型識別**：如何自動判斷「這份考卷屬於哪個版型」
4. **維護成本**：每個新版型都需要建立模板，長期維護負擔

### 評估結論

**建議：先完成 Phase 3 Word 輸出，再評估版型模板。**

理由：
- PyMuPDF 補救對掃描 PDF 已確認無效（見第二、三節）
- 版型模板需要大量同版本樣本才能發揮效用，目前樣本不足
- 當累積到**每版型 ≥ 10 份**樣本後，版型模板策略才有足夠的統計基礎

### 版型模板的合理時機

當累積到每版型 ≥ 10 份樣本後：
1. 用現有管線對所有樣本批次提取
2. 對同版型的 bbox 做聚類分析（K-means 或 DBSCAN on bbox 座標）
3. 高頻出現的 bbox cluster → 版型固定元素
4. 輸出版型模板 JSON，供正式提取時過濾

---

## 五、Form 塌縮修正策略評估（2026-04-01）

> **背景：** Form 塌縮已由場次 #1/#3 確認為通病。sample2、sample4（HA114/M 版型）與 sample6 P3/P4/P6（NA114lot 第 2–3 回）均重現，根本原因是選擇題區塊外框線使 Surya layout model 將整區判定為單一 Form block（面積比 82–92%），導致逐題提取失敗。

### 兩個候選修正方向

#### 方案 A：OpenCV 預處理（塗白外框線）

**做法：**
1. `fitz.Matrix(2, 2)` 高解析度渲染考卷頁面為圖像（2x 以確保線條可偵測）
2. OpenCV `HoughLinesP` 偵測長直線（水平 + 垂直，長度門檻 ≈ 頁寬/頁高的 40%）
3. 用白色矩形遮蓋偵測到的框線像素（塗白）
4. 將塗白後的圖像存為暫存 PDF 後送入 Marker

**優點：**
- 從根源解決：Surya 看不到外框，自然將選擇題各項判定為獨立 block
- 不需要外部 API，純本地處理

**缺點：**
- 複雜度中高：需要嵌入 Marker 的輸入預處理步驟
- 風險：若考卷有其他非裝飾性框線（例如題目說明框），可能誤塗白
- 掃描品質差的考卷（歪斜、低對比）直線偵測可能失效
- 暫存圖像 PDF 的 DPI 轉換可能影響 OCR 精度

**適用場景：** 框線為連續直線且掃描品質足夠的版型（HA114/M/NA114 等主流版型）

---

#### 方案 B：VLM 救援（Claude API 截圖辨識）

**做法：**
1. 在 `extractor.py` 提取後，偵測異常大的 Form block（`area_ratio ≥ 0.25`，即現有 `analyze_run.py` 的警告條件）
2. 以 `fitz` 裁切該 Form block 的 bbox 區域為圖像
3. 呼叫 Claude API（`claude-sonnet-4-6`）：傳入圖像 + prompt，要求輸出結構化 JSON
   - Prompt 指示：「這是台灣數學考卷的選擇題區塊，請提取每題題號、題目文字（含 LaTeX）及選項，輸出為 JSON array」
4. 解析 API 回傳的 JSON，替換原始塌縮的 Form block

**優點：**
- 實作複雜度低（50 行以內）
- 精準度高：VLM 對結構化考卷格式理解能力強
- 不干涉 Marker 的正常 OCR 流程，屬後處理補救

**缺點：**
- 有 API 費用：每頁約 1–2 次 API 呼叫，批次處理成本需評估
- 依賴外部服務：網路中斷或 API 異常會影響管線
- 輸出品質依賴 prompt 設計，需要測試與調整

**適用場景：** 作為 A 方案失效時的後備，或在 API 費用可接受的情況下直接採用

---

### 比較摘要

| 面向 | 方案 A（OpenCV） | 方案 B（VLM） |
|------|----------------|--------------|
| 實作複雜度 | 中高 | 低 |
| 本地執行 | ✅ 是 | ❌ 需要 API |
| 準確度風險 | 🟡 歪斜/誤塗白風險 | ✅ VLM 理解能力強 |
| 費用 | 無 | 有（每次 API 呼叫） |
| 干涉 Marker 流程 | 是（前處理） | 否（後處理） |
| 推薦優先序 | Phase 3 後期 | Phase 3 後期 |

### 建議決策

**Phase 3 先不修正 Form 塌縮**，原因：
1. Word 輸出（Phase 3）可以先跳過 Form 塌縮的頁面，輸出警告標記提醒人工介入
2. 方案 B（VLM）在 Phase 3 完成後評估，作為 Phase 4 AI 審查的延伸功能更合適
3. 目前僅 HA114/M 版型受影響，NA114/KA114 版型（樣本量多）不受影響

**觸發重評時機：** 當有 HA114/M 版型的大量樣本需要批次處理時，再實作修正方案。

---

## 六、版型配置長期策略（2026-04-01）

### 現況定位

`layout_configs/NA114.yaml` 是為了修正 Phase 3 中「右欄 SectionHeader 切斷左欄題目」的 regression 而引入的 bridge 機制。它的正式定位是：

**短期（Phase 3）：** 人工填寫，解決特定版型的排序問題
**中期（Phase 4）：** AI 分析第一次跑出的 JSON，自動草稿 YAML，人工確認
**長期（Phase 4 穩定後）：** YAML 退為邊緣案例的 manual override，主流程改由 role 標注取代

### 多版型管理規則

| 規則 | 說明 |
|------|------|
| 一版型一檔案 | `layout_configs/NA114.yaml`、`layout_configs/HA114.yaml`，版型固定後長期複用 |
| 命名依版型代號 | 對應試卷版本，可在 YAML 的 `version` 欄位補充描述（如：「七年級數學 第一冊」） |
| `section_dividers` 使用 prefix match | 改為「content 以字串開頭」而非 exact match，避免 OCR 微差（如 `"三、計算題"` 涵蓋所有分號/配分變體）— **待 Phase 3 後期實作** |
| 新版型的建立流程 | 先跑一次無 config 的 OCR → 從 JSON 找 SectionHeader blocks → 人工確認 → 填入 YAML |

### YAML 填寫引導（現階段人工流程）

```bash
# Step 1：先跑一次無 config 的 OCR，取得 JSON
python src/main.py --input "data/input/new_version.pdf"

# Step 2：從 JSON 找 SectionHeader，確認哪些需要作為分節點
python -c "
import json, sys
sys.stdout.reconfigure(encoding='utf-8')
with open('data/output/extracted_data.json', encoding='utf-8') as f:
    data = json.load(f)
for page in data:
    for b in page['blocks']:
        if b['block_type'] == 'SectionHeader':
            print(repr(b['content']), b['bbox'])
"

# Step 3：根據輸出建立新版型 YAML（複製 NA114.yaml 為範本修改）
```

### 版型配置與 Phase 4 AI 的關係

Phase 4 的 Role Classifier 直接分析 block content，可自動判斷哪些是 `"section"` 角色。
當 Phase 4 穩定後，`section_dividers` 的需求會降低——因為 sort_blocks 可以改用 role 欄位（Phase 4 填入的 `"section"`）作為分節點依據，而不需要事先在 YAML 中宣告字串。

**最終狀態（Phase 4 後）：** `--layout-config` 變為可選的進階參數，大多數考卷不需要指定。
