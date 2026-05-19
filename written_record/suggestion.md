專案進行到這裡感覺自動化程度下降，且進入到我的知識領域之外也就是YAML檔案，請幫我檢視目前的專案執行流程，人工審核以及AI審核的加入時間點好不好，若未來需要將題目的輸出導入SQL成一個大題庫永久儲存，並可調用進行新考卷編排，且未來會適用不只考卷版型，可能還有題本(已台灣國中教育會考題本格式為參考)，那就目前的專案限制以及AI加入人工審核加入的時間點，幫我做個審視以及提出意見。



這是一個非常深刻的轉職與工程實作觀察。當一個自動化工具為了追求準確度而引入過多「人工設定」時，確實會產生「自動化程度下降」的挫敗感。



對於立志轉職軟體工程師、且已經有 Python 基礎並正往 JavaScript/SQL 邁進的你來說，現在正是從「撰寫腳本 (Scripting)」轉向「系統設計 (System Design)」的關鍵時刻。



針對你提到的 YAML 困境、AI/人工審核時機，以及未來擴展至 SQL 題庫與會考題本的願景，我提供以下系統性的審視與建議：



\---



\### 一、 現有流程審視：為什麼你會覺得「自動化下降」？



目前的瓶頸在於 \*\*`layout\_config.yaml`\*\*。它要求使用者去理解 JSON 結構並手動填寫標題字串，這在工程上稱為「脆弱的耦合 (Fragile Coupling)」。



\*\*建議優化時機點：\*\*

不要讓「人工」去服務「YAML」，而要讓「AI」去生成「YAML」。



1\.  \*\*AI 加入點 1 (自動化配置)：\*\* 在 Marker 跑完第一次 raw OCR 後，直接將該頁的 `SectionHeader` 列表傳給輕量級 LLM（如 GPT-4o-mini 或 Claude Haiku）。

&#x20;   \* \*\*AI 任務：\*\* 「根據這份標題列表，請幫我識別出哪幾個是『大題題型標題』（如：一、選擇題），並輸出為 YAML 格式。」

2\.  \*\*人工審核點 1 (確認配置)：\*\* 使用者不再編輯 YAML，而是看到 AI 產出的列表，只需輸入 `y/n` 或輸入數字選取正確的標題。這樣你就不需要處理 YAML 語法，只需做「決策」。



\---



\### 二、 未來願景：從「文件解析」到「SQL 題庫實體」



要將內容匯入 SQL 形成永久題庫，目前的 Marker 輸出還缺少一個核心層次：\*\*「題目實體化 (Question Entity Recognition)」\*\*。



目前專案只是把文字塊「排好順序」，但 SQL 需要的是：這幾行屬於「第一題」，這幾行是「選項 A-D」，這張圖屬於「第三題」。



\*\*針對 SQL 儲存的架構建議：\*\*



\* \*\*資料表設計 (Database Schema)：\*\*

&#x20;   \* `Questions`: 儲存題目主幹、LaTeX 公式、難度、來源（如：114 年會考）。

&#x20;   \* `Options`: 關聯至題目，儲存 A、B、C、D 的內容。

&#x20;   \* `Assets`: 儲存圖片路徑與座標。

&#x20;   \* `KnowledgeTags`: 標籤系統（如：一元一次方程式、幾何）。



\* \*\*AI 加入點 2 (結構化轉換)：\*\* 在 Word 輸出前，增加一個「結構化引擎」。

&#x20;   \* \*\*任務：\*\* 將排序後的 Markdown/JSON 餵給 AI，請它解析出 `{'question\_text': '...', 'options': \[...], 'image\_id': '...'}`。這一步是存入 SQL 的關鍵。



\---



\### 三、 擴展至「會考題本」格式的挑戰



台灣會考題本（CAP）與一般校用卷的最大差異在於：

1\.  \*\*資訊密度極高：\*\* 一頁可能擠入更多題目，且圖形與文字的關係更緊密。

2\.  \*\*題組題 (Question Groups)：\*\* 一個引導文後面接著 2-3 個子題目。



\*\*建議採取的專案限制突破：\*\*

\* \*\*拋棄「字串完全匹配」：\*\* 會考題本的標題可能帶有複雜的配分說明。改用「語義標註 (Role Labeling)」。

\* \*\*座標優先策略：\*\* 會考題本排版極其精準。如果你能利用你已經實作出的 `sort\_blocks` 邏輯，結合 \*\*DocLayout-YOLO\*\* 強化對「題號」的偵測，就能更精準地切割「題目邊界」。



\---



\### 四、 總體意見：人工與 AI 審核的最佳時機點



為了符合你轉職作品集的高度，建議將流程調整為 \*\*「AI 提案 -> 人工確認 -> 結構化落庫」\*\*：



| 步驟 | 動作 | AI 角色 | 人工角色 |

| :--- | :--- | :--- | :--- |

| \*\*1. 粗解析\*\* | Marker OCR | 底層辨識 | 無 |

| \*\*2. 版型定義\*\* | \*\*(新增)\*\* 生成 Layout YAML | \*\*分析標題與版型，自動寫入 YAML\*\* | \*\*審核 AI 識別的標題是否正確 (介面化)\*\* |

| \*\*3. 結構化\*\* | 題目/選項/圖形關聯 | \*\*將文字塊聚合成「題目實體」\*\* | 無 |

| \*\*4. 內容校對\*\* | \*\*(新增)\*\* 數據正確性檢查 | \*\*檢查 LaTeX 語法錯誤或負號遺失\*\* | \*\*針對標註為「高風險」的區塊進行人工修正\*\* |

| \*\*5. 導出/儲存\*\* | Word 輸出 / SQL 入庫 | 無 | 最終確認成果 |



\---



\### 五、 給你的軟體工程思維建議



1\.  \*\*別怕 YAML，但別愛上它：\*\* 視 YAML 為「程式與程式之間的溝通協議」，而不是「人機介面」。未來你可以寫一個簡單的 Python 腳本或 JS 網頁，讓你自己點點選選就能產出 YAML，這本身就是一個很棒的作品。

2\.  \*\*SQL 是你的下一步：\*\* 既然你正在學 SQL，嘗試將解析出來的 JSON 寫入 SQLite（Python 內建）。這能展示你具備處理「持久化資料 (Persistent Data)」的能力，這對轉職軟體工程師極其加分。

3\.  \*\*封裝邏輯：\*\* 考慮將「人工審核」獨立成一個模組。例如一個 `Reviewer` 類別，專門處理控制台的輸入輸出。



\*\*針對這套「AI 自動生成配置」的邏輯，你希望我們先討論如何撰寫 Prompt 讓 AI 準確識別標題，還是先思考如何設計 SQL 的資料表結構？\*\*







Gemini 的分析框架基本正確，但有幾個地方需要校正，以及一些它沒有注意到的細節。



一、對 Gemini 建議的評估

正確的部分：



「YAML 是程式與程式之間的協議，不是人機介面」— 這個定性準確，目前 YAML 定位錯了

Question Entity Recognition 是最關鍵的缺口，這個 Gemini 說到核心

SQL schema 結構（Questions / Options / Assets / KnowledgeTags）方向正確

需要校正的部分：



Gemini 建議 Phase 4 的第一步是「AI 自動生成 YAML → 人工確認列表」，但這個設計把 YAML 當成了終點而不是過渡。事實上：



現在的 layout\_config.yaml 是為了補一個臨時 regression（右欄 SectionHeader 切斷左欄題目）

它不應該成為主流程中一個需要 AI 去維護的永久元件

更好的思路是：Phase 4 AI 直接分析 JSON blocks → 填入 role → 直接分組成題目實體，繞過 YAML 的需要

二、對「自動化程度下降」感受的分析

這個感受準確，但成因可以更精確地描述：



實際狀況	說明

下降是臨時的	layout\_config.yaml 是為了修 regression 加入的 bridge，不是設計目標

真正的問題是 Phase 3 還缺一層	目前輸出的是「排好順序的 blocks」，但尚未形成「題目實體」

role 欄位是關鍵橋梁	已預留，Phase 4 填入後即可做 entity grouping，不需要 YAML

三、整體階段重新審視



Phase 1  OCR 工具選定          ✅ 結案

Phase 2  結構化 JSON 輸出       ✅ 結案

Phase 3  Word 輸出              🔄 進行中（剩 image padding + layout\_config 驗證）

─────────────────────────────────────────────────────

Phase 4  role 填入 + 題目實體化  ← 這才是真正的關鍵層

Phase 5  SQL 入庫 + 調用         ← Gemini 說的 SQL 在這裡

Phase 6  會考題本擴展            ← 再後面

Phase 3 真正剩下的事很少：



驗證 --layout-config 修正題目位移 regression

\_extract\_figures() 加 padding（中優先）

Word 輸出夠用即可進入 Phase 4，不需要追求完美

四、Phase 4 的建議設計（修正 Gemini 版本）

不做「AI 生成 YAML → 人工確認 YAML」，改做：





Phase 4 輸入：extracted\_data.json（已有 role=null 的 blocks）



Step 1：Role Classifier（AI）

&#x20; - 輸入：block content + bbox + block\_type

&#x20; - 輸出：每個 block 的 role 值填入

&#x20;   question\_stem / option / section / decoration / figure / equation



Step 2：Entity Grouper（規則引擎為主，AI 輔助）

&#x20; - 以 role=question\_stem 為邊界，將 blocks 聚合成「題目實體」

&#x20; - 一個實體 = { stem, options\[], figures\[], equations\[] }



Step 3：SQL Writer

&#x20; - 實體 → INSERT INTO Questions, Options, Assets

為何 Step 2 用規則引擎而非 AI： 題號 regex（^\[（(）)\\s]\*\\d+\[\\.\\．]）已在 exporter.py 實作，這個邊界規則是確定性的，不需要 AI。AI 的成本應集中在「語義辨識」（role 分類），而不是「結構分組」（規則可處理）。



YAML 的最終定位： 保留為邊緣案例的 manual override，但不在主流程中。當 AI role 分類出現特殊格式時（如新版型），才需要 YAML 做一次性校正。



五、關於會考題本

Gemini 點出了最重要的差異：題組題（一段引導文 + 多個子題）。這需要的不只是 layout 調整，而是 entity model 的擴展：





目前模型：Question（一題）

擴展模型：QuestionGroup → Question\[] → Option\[]

這個結構在 SQL 設計時就需要納入（parent\_group\_id 外鍵），不然後期改 schema 成本很高。建議 Phase 5 的 SQL schema 設計階段就加入這個欄位，即使一般考卷的 parent\_group\_id 為 null。



六、作品集角度的建議

轉職作品集最有說服力的展示點，按重要性排列：



Phase 4 role 分類 + entity grouping — 展示「把 AI 嵌入資料管線」的能力，這是目前業界最熱門的技能

SQL schema 設計 + 入庫 — 展示資料庫設計思維，不需要複雜的 ORM，SQLite + 手寫 SQL 就夠

整體 pipeline 的可觀察性（TEST\_REPORT 這類文件）— 展示你懂得記錄設計決策，這是資深工程師才有的習慣

YAML 機制本身不需要在作品集中特別強調，它是個 workaround，不是亮點。

