進入 Phase 4「AI 介入解決題目實體化」是專案邁向自動化題庫最關鍵的一步。從 `suggestion_2.md` 的測試紀錄來看，目前已經觸及了文件 AI 領域最核心的挑戰：**「語義理解與模型破碎化輸出的對抗」**。

針對 `suggestion_2.md` 中提出的問題與處理方式，以下是深入的技術評估與改進建議：

### 1. 關於 Role Classifier 對非選擇題失靈（Role: null）的看法

目前的失敗原因在於 Prompt 過於依賴「特徵模式」（如括號、選項）而非「功能邏輯」。

* **問題診斷：** AI 在處理填充題與計算題時，因為沒看到 `( )` 或 `A.B.C.D`，導致其判斷邏輯陷入真空。這說明目前的 Role 分類器缺乏「上下文感知」。
* **建議對策：**
    * **注入「區域上下文」：** 傳送給 AI 的不應只是單個 block，而是應包含該頁面當前的 `SectionHeader`。若 AI 知道目前處於「二、填充題」區段，它對「1.」開頭的 block 標註為 `question_stem` 的信心值會大幅提升。
    * **定義「寬鬆型題幹」：** 在 Prompt 中明確定義：在數學考卷中，任何位於大題標題之後、且以數字開頭的獨立段落，若無選項特徵，應優先視為 `question_stem`（題幹）而非 `decoration`。

### 2. 關於「假實體 Q25」與 Marker OCR 碎片化問題

這是最棘手的工程問題。Marker OCR 有時會將一個語意完整的題目拆成兩個 block，導致 AI 誤判。

* **問題診斷：** Q7 的後半段被標註為 `question_stem`，反映出 AI 對「題目起始特徵」的權重過高，而忽略了「語意完整性」。
* **建議處理方式：**
    * **引入「空間邊距」邏輯：** 在 Entity Grouper 階段，除了依賴 AI 的 Role 標註，應加入硬性的座標判定。若兩塊文字在垂直方向的距離極短（小於行高的 1.5 倍），且第二塊文字**不符合**嚴格的題號正則表達式（如 `^\d+[\.．]`），則應強制將其合併為 `continuation`。
    * **多輪驗證機制：** 讓 AI 同時看 Block N 與 Block N-1。詢問 AI：「Block N 是否為 Block N-1 的語意延續？」這比單純分類 Role 更能解決碎片化問題。

### 3. 對 Content Verifier（驗證器）表現的評價

這部分表現最為驚艷，14 個發現均屬實，說明 AI 在「邏輯校對」上的能力遠高於「版面分類」。

* **看法：** 這證實了專案的方向正確——將 AI 用在它最擅長的「語義審查」。
* **延伸應用：** 既然驗證器能精準抓到 LaTeX 遺漏 +/- 號，未來可以將此結果反饋給 SQL 入庫階段，自動在資料庫中將這些題目打上 `is_flagged = True` 的標籤，待人工複審，這能極大地降低題庫出錯率。

### 4. 針對「題目實體化」流程的優化建議

目前的流程是 `Role 分類 -> Entity 聚合`。為了應對會考題本等更複雜的格式，建議考慮以下調整：

* **先「分箱」再「細分」：** 1.  利用 `section_dividers` 將考卷切成幾大塊（如：選擇題區、填充題區）。
    2.  對「選擇題區」採用嚴格的「題幹+選項」匹配。
    3.  對「非選擇題區」採用「題號間隔」匹配（即：兩個題號之間的所有 block 均屬於上一題）。
* **SQL 準備動作：** 在實體化過程中，應開始為每個 Question Entity 產生一個 **UUID** 或 **Hash**（基於內容）。這能避免在 Phase 5 入庫時，因為重複執行解析而產生重複的題目數據。

### 總結建議

`suggestion_2.md` 中顯示的「Q25 假實體」和「Role: null」並非專案的挫敗，而是**定義了 Phase 4 剩餘工作的範疇**。

接下來的關鍵點不在於更強的模型，而在於**「更精緻的上下文注入」**（讓 AI 知道它在哪一題、哪一區）以及**「空間座標與語義標籤的雙重校驗」**。當這兩者結合時，ExamParser 才能真正具備處理「台灣國中教育會考」這種高密度、多變化版型題本的能力。

**您是否希望我針對「如何優化給 AI 的 Prompt，使其能結合 SectionHeader 進行分類」提供具體的範本？**

這是一份為你的 VibeCoding 專門設計的 **Prompt 範本 (System Prompt)**。這份範本的目標是直接寫入你的 Python 程式碼中，當作呼叫 LLM API（如 Claude 或 Gemini）時的系統指令。

這個範本針對了你在 `suggestion_2.md` 中遇到的「非選擇題 Role: null」以及「Q25 碎片化」痛點，導入了**「區段上下文 (Section Context)」**與**「延續性 (Continuation)」**的判斷機制。



你可以將這段範本提供給你的 AI 編程助手（例如 Claude Code），並跟它說：*「請使用這個 Prompt 邏輯，幫我重構 Phase 4 的 Entity Grouper 模組。」*

---

### 🤖 API System Prompt 範本 (放入程式碼供分類模型使用)

```text
你是一個專業的台灣國中數學考卷結構解析專家 (Document AI)。
你的任務是接收一系列經由 OCR 辨識出來的「文字區塊 (Blocks)」，並將它們分類、聚合為完整的「題目實體 (Question Entities)」。

【輸入資料結構】
你將收到一個 JSON 陣列，包含當前頁面的文字區塊。每個區塊包含：
- id: 區塊編號
- text: 區塊文字內容 (可能包含 LaTeX)
- bbox: 空間座標 [x0, y0, x1, y1]
- current_section: 該區塊所屬的大題題型（例如："一、選擇題"、"二、填充題"、"三、計算題"）

【分類標籤定義 (Role)】
請為每個區塊標註以下其中一種 Role：
1. `question_stem` (題幹)：題目的主要敘述，通常以題號（如 "1.", "(2)", "①"）開頭。
2. `option` (選項)：選擇題的選項，通常以 "(A)", "B.", "C)" 開頭。
3. `continuation` (語意延續)：屬於上一題的內容，但被 OCR 意外切斷的碎片（例如跨行的公式、沒有題號的純文字敘述）。
4. `decoration` (裝飾/無效資訊)：頁首、頁尾、配分說明或無關題目的雜訊。

【嚴格判斷規則 (CRITICAL RULES)】
1. 區段上下文依賴 (Section Context)：
   - 如果 `current_section` 包含「填充題」、「計算題」或「非選擇題」，絕對不要預期會出現 `option`。在此區段內，任何以數字開頭的獨立敘述，皆應視為 `question_stem`。
   
2. 碎片聚合與防呆 (The Q25 Rule)：
   - 如果一個區塊的 `text` 沒有明確的題號開頭，且它緊接在一個 `question_stem` 或 `continuation` 之後，請將其標註為 `continuation`。
   - 絕對不可以將沒有題號的文字塊標註為新的 `question_stem`（這會產生假實體）。

3. 空間邏輯輔助 (Spatial Logic)：
   - 若當前區塊的 text 為短字串（如單獨一個數學公式），且無法獨立成題，請標註為 `continuation`，並指派給前一個 `question_stem`。

【輸出格式】
請輸出純 JSON 格式，將區塊聚合為實體陣列：
[
  {
    "entity_id": "Q1",
    "section": "二、填充題",
    "question_stem": "完整的題目文字 (若有 continuation 請在此合併)",
    "options": [], 
    "source_block_ids": ["block_5", "block_6"] 
  }
]
```

---

### 💡 VibeCoding 實作引導 (如何讓 AI 寫出對應的 Code)

除了給 API 看的 Prompt，當你在指揮你的編程 AI (Claude Code/Cursor) 撰寫這段邏輯時，可以使用以下這段話作為你的開發指令 (User Prompt)：

> **給編程 AI 的指令：**
> 「我要開發 Phase 4 的題目實體化功能。請幫我寫一個 Python 函數 `process_blocks_to_entities(blocks, current_section_title)`。
> 
> 實作細節要求：
> 1. 請將傳入的 `blocks` 結合上面的 System Prompt 餵給 LLM API。
> 2. API 回傳 JSON 後，程式要能解析這個 JSON，並生成一個包含 UUID 的 `QuestionEntity` 物件（為了之後匯入 SQL 做準備）。
> 3. 請實作一個錯誤處理機制：如果 API 產生的實體包含 `options` 但 `current_section` 是『填充題』，在終端機印出 `[Warning] 題型與選項不匹配`，標記需要人工審核。
> 4. 程式碼只需輸出這個修改的部分，保持簡潔 (Using Diff-Only)。」

---

### 🎯 這個範本能解決什麼問題？

1. **消滅 Role: null：** 透過規則 1，AI 知道了自己身處「填充題」的世界，它就不會再因為找不到 (A)(B)(C)(D) 而當機。
2. **解決假實體 Q25：** 透過規則 2 的強制性指令，如果 OCR 把一個題目切成兩半，下半部因為沒有題號，會被強制降級為 `continuation`，並在最終輸出時合併進 `question_stem` 裡。
3. **保留資料溯源：** 輸出格式中的 `source_block_ids` 非常重要。未來在做人工審核 UI 時，你可以利用這些 ID 回去 PDF 上畫出紅色的框框，告訴使用者「這段題目是從這兩個區塊合併來的」，大幅提升人工審核的效率。