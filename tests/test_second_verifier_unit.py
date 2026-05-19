#!/usr/bin/env python
# tests/test_second_verifier_unit.py
# SecondVerifier 單元測試（mock Vision API，0 token 消耗）
#
# 使用方式：
#   .\venv_marker\Scripts\Activate.ps1
#   python tests/test_second_verifier_unit.py
#
# 測試涵蓋：
#   T1–T3  _select_targets  三種觸發條件
#   T4     _select_targets  正常題不被選中
#   T5–T7  _apply           三個信心度區間的寫入行為
#   T8–T9  _rebuild_option_blocks  保留 bbox / 新建 block
#   T10    Vision API 失敗不 crash

from __future__ import annotations

import copy
import sys
import os
import types
import unittest
from unittest.mock import MagicMock, patch

# ── 讓 tests/ 能 import src/ ──────────────────────────────────────────────────
_SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
sys.path.insert(0, _SRC)

# ── 在 import SecondVerifier 之前，mock 掉所有外部依賴 ────────────────────────
# yaml / anthropic / fitz 在 CI / 單元測試環境可能未安裝
_yaml_mock = MagicMock()
_yaml_mock.safe_load.return_value = {
    "model": "claude-mock-1",
    "max_tokens": 512,
    "api_key_env": "ANTHROPIC_API_KEY",
}
sys.modules.setdefault("yaml", _yaml_mock)
sys.modules.setdefault("anthropic", MagicMock())
sys.modules.setdefault("fitz", MagicMock())

os.environ.setdefault("ANTHROPIC_API_KEY", "sk-test-mock")

from second_verifier import SecondVerifier, _rebuild_option_blocks  # noqa: E402

# ── 輔助：建立測試用 SecondVerifier（繞過 __init__ 的檔案 IO）────────────────

def _make_verifier(conf_update=0.88, conf_flag=0.60) -> SecondVerifier:
    v = object.__new__(SecondVerifier)
    v.model       = "claude-mock-1"
    v.max_tok     = 512
    v.pdf_path    = "fake.pdf"
    v.conf_update = conf_update
    v.conf_flag   = conf_flag
    v.client      = MagicMock()
    return v


# ── 輔助：最小合法 entity ─────────────────────────────────────────────────────

def _base_entity(**overrides) -> dict:
    e = {
        "question_no": 1,
        "page": 1,
        "stem_text": "原始題幹",
        "stem": {"bbox": [0, 0, 100, 50]},
        "options": [
            {"bbox": [0, 60, 100, 80], "content": "(A) 原A", "block_type": "ListItem",
             "image_path": None, "role": "option"},
            {"bbox": [0, 85, 100, 105], "content": "(B) 原B", "block_type": "ListItem",
             "image_path": None, "role": "option"},
        ],
        "continuations": [],
        "equations": [],
        "has_review": False,
    }
    e.update(overrides)
    return e


# ─────────────────────────────────────────────────────────────────────────────
# T1–T4  _select_targets
# ─────────────────────────────────────────────────────────────────────────────

class TestSelectTargets(unittest.TestCase):

    def setUp(self):
        self.v = _make_verifier()

    def test_t1_has_review_triggers(self):
        """T1：has_review=True 的題目應被選中。"""
        entities = [_base_entity(has_review=True), _base_entity(question_no=2)]
        result = self.v._select_targets(entities)
        self.assertIn(0, result)
        self.assertNotIn(1, result)

    def test_t2_low_arbiter_confidence_triggers(self):
        """T2：arbiter.confidence < conf_flag 的題目應被選中。"""
        entities = [
            _base_entity(arbiter={"confidence": 0.50}),
            _base_entity(question_no=2, arbiter={"confidence": 0.65}),
        ]
        result = self.v._select_targets(entities)
        self.assertIn(0, result)
        self.assertNotIn(1, result)

    def test_t3_missing_options_with_option_marker_triggers(self):
        """T3：options 為空且 stem_text 含 '(A)' 應被選中。"""
        entities = [
            _base_entity(options=[], stem_text="題幹 (A) 甲 (B) 乙"),
            _base_entity(question_no=2, options=[], stem_text="無選項標記的開放題"),
        ]
        result = self.v._select_targets(entities)
        self.assertIn(0, result)
        self.assertNotIn(1, result)

    def test_t4_normal_entity_not_triggered(self):
        """T4：正常題（has_review=False, 高信心, 有 options）不應被選中。"""
        entities = [
            _base_entity(
                has_review=False,
                arbiter={"confidence": 1.0},
            )
        ]
        result = self.v._select_targets(entities)
        self.assertEqual(result, [])

    def test_t4b_arbiter_missing_defaults_to_no_trigger(self):
        """T4b：沒有 arbiter 欄位時，預設信心度 1.0，不應觸發。"""
        entities = [_base_entity()]
        result = self.v._select_targets(entities)
        self.assertEqual(result, [])


# ─────────────────────────────────────────────────────────────────────────────
# T5–T7  _apply（信心度三個區間）
# ─────────────────────────────────────────────────────────────────────────────

class TestApply(unittest.TestCase):

    def setUp(self):
        self.v = _make_verifier()

    def _vision_result(self, confidence: float) -> dict:
        return {
            "stem":       "Vision 修正後題幹",
            "options":    ["(A) Vision甲", "(B) Vision乙"],
            "confidence": confidence,
            "changes":    "修正了某字",
        }

    def test_t5_high_confidence_updates_stem_text(self):
        """T5：confidence >= conf_update → stem_text 更新為 Vision 版本。"""
        entity = _base_entity()
        self.v._apply(entity, self._vision_result(0.95))

        self.assertEqual(entity["stem_text"], "Vision 修正後題幹")
        self.assertIn("second_verify", entity)
        self.assertAlmostEqual(entity["second_verify"]["confidence"], 0.95)

    def test_t5_high_confidence_updates_options(self):
        """T5b：confidence >= conf_update → options 內容更新。"""
        entity = _base_entity()
        self.v._apply(entity, self._vision_result(0.95))

        texts = [b["content"] for b in entity["options"]]
        self.assertIn("(A) Vision甲", texts)
        self.assertIn("(B) Vision乙", texts)

    def test_t6_mid_confidence_does_not_update_stem(self):
        """T6：conf_flag <= confidence < conf_update → stem_text 不更新。"""
        entity = _base_entity()
        original_stem = entity["stem_text"]
        self.v._apply(entity, self._vision_result(0.75))

        self.assertEqual(entity["stem_text"], original_stem)
        self.assertIn("second_verify", entity)
        self.assertFalse(entity.get("has_review"))

    def test_t7_low_confidence_sets_has_review(self):
        """T7：confidence < conf_flag → has_review 確保為 True。"""
        entity = _base_entity(has_review=False)
        self.v._apply(entity, self._vision_result(0.45))

        self.assertTrue(entity["has_review"])
        stem_original = _base_entity()["stem_text"]
        self.assertEqual(entity["stem_text"], stem_original)

    def test_t7_second_verify_field_always_written(self):
        """T7b：無論信心度高低，second_verify 欄位一定被寫入。"""
        for conf in (0.95, 0.75, 0.45):
            entity = _base_entity()
            self.v._apply(entity, self._vision_result(conf))
            self.assertIn("second_verify", entity, f"second_verify 缺失（confidence={conf}）")

    def test_t5_none_stem_skips_stem_update(self):
        """T5c：Vision 回傳 stem=None 時，不更新 stem_text。"""
        entity = _base_entity()
        original = entity["stem_text"]
        result = {"stem": None, "options": [], "confidence": 0.95, "changes": None}
        self.v._apply(entity, result)
        self.assertEqual(entity["stem_text"], original)

    def test_boundary_exactly_conf_update(self):
        """邊界：confidence == conf_update (0.88) → 更新。"""
        entity = _base_entity()
        self.v._apply(entity, self._vision_result(0.88))
        self.assertEqual(entity["stem_text"], "Vision 修正後題幹")

    def test_boundary_exactly_conf_flag(self):
        """邊界：confidence == conf_flag (0.60) → 不更新、不 flag。"""
        entity = _base_entity()
        original = entity["stem_text"]
        self.v._apply(entity, self._vision_result(0.60))
        self.assertEqual(entity["stem_text"], original)
        self.assertFalse(entity.get("has_review"))


# ─────────────────────────────────────────────────────────────────────────────
# T8–T9  _rebuild_option_blocks
# ─────────────────────────────────────────────────────────────────────────────

class TestRebuildOptionBlocks(unittest.TestCase):

    def _orig_options(self):
        return [
            {"bbox": [0, 60, 100, 80], "content": "(A) 原A", "block_type": "ListItem",
             "image_path": None, "role": "option"},
            {"bbox": [0, 85, 100, 105], "content": "(B) 原B", "block_type": "ListItem",
             "image_path": None, "role": "option"},
        ]

    def test_t8_preserves_bbox(self):
        """T8：有 bbox 的原 block 應保留 bbox，只更新 content。"""
        orig = self._orig_options()
        new_texts = ["(A) 新A", "(B) 新B"]
        rebuilt = _rebuild_option_blocks(orig, new_texts)

        self.assertEqual(len(rebuilt), 2)
        self.assertEqual(rebuilt[0]["content"], "(A) 新A")
        self.assertEqual(rebuilt[0]["bbox"], [0, 60, 100, 80])
        self.assertEqual(rebuilt[1]["content"], "(B) 新B")
        self.assertEqual(rebuilt[1]["bbox"], [0, 85, 100, 105])

    def test_t8_removes_corrected_content(self):
        """T8b：重建後應移除 corrected_content，以 Vision 結果為準。"""
        orig = self._orig_options()
        orig[0]["corrected_content"] = "(A) 舊修正版"
        rebuilt = _rebuild_option_blocks(orig, ["(A) 新A", "(B) 新B"])
        self.assertNotIn("corrected_content", rebuilt[0])

    def test_t9_creates_new_block_when_orig_exhausted(self):
        """T9：Vision 回傳的選項數 > 原 options 數，多餘的建立新 block。"""
        orig = self._orig_options()  # 只有 2 個
        new_texts = ["(A) 新A", "(B) 新B", "(C) 新C", "(D) 新D"]
        rebuilt = _rebuild_option_blocks(orig, new_texts)

        self.assertEqual(len(rebuilt), 4)
        # 前兩個保留舊 bbox
        self.assertEqual(rebuilt[0]["bbox"], [0, 60, 100, 80])
        # 後兩個是新建的，source 為 second_verify
        self.assertEqual(rebuilt[2]["source"], "second_verify")
        self.assertIsNone(rebuilt[2]["bbox"])
        self.assertEqual(rebuilt[3]["content"], "(D) 新D")

    def test_t9_empty_orig_creates_all_new_blocks(self):
        """T9b：原 options 為空時，全部建立新 block。"""
        rebuilt = _rebuild_option_blocks([], ["(A) 甲", "(B) 乙"])
        self.assertEqual(len(rebuilt), 2)
        for blk in rebuilt:
            self.assertEqual(blk["source"], "second_verify")
            self.assertIsNone(blk["bbox"])

    def test_t8_skips_empty_texts(self):
        """T8c：Vision 回傳空字串的選項應被跳過。"""
        orig = self._orig_options()
        rebuilt = _rebuild_option_blocks(orig, ["(A) 有內容", "", "(C) 也有"])
        texts = [b["content"] for b in rebuilt]
        self.assertNotIn("", texts)
        self.assertEqual(len(rebuilt), 2)


# ─────────────────────────────────────────────────────────────────────────────
# T10  Vision API 失敗不 crash
# ─────────────────────────────────────────────────────────────────────────────

class TestVisionFailure(unittest.TestCase):

    def setUp(self):
        self.v = _make_verifier()

    def test_t10_api_failure_returns_none(self):
        """T10a：Vision API 拋出例外時，_call_vision 回傳 None 而非 crash。"""
        self.v.client.messages.create.side_effect = RuntimeError("network error")
        result = self.v._call_vision("fake_b64", _base_entity())
        self.assertIsNone(result)

    def test_t10_invalid_json_returns_none(self):
        """T10b：Vision 回傳非 JSON 文字時，_call_vision 回傳 None。"""
        mock_msg = MagicMock()
        mock_msg.content[0].text = "這不是 JSON"
        self.v.client.messages.create.return_value = mock_msg
        result = self.v._call_vision("fake_b64", _base_entity())
        self.assertIsNone(result)

    def _make_mock_doc(self, page_count=2):
        fitz_mock = sys.modules["fitz"]
        mock_doc = MagicMock()
        mock_page = MagicMock()
        mock_doc.__getitem__ = MagicMock(return_value=mock_page)
        mock_doc.close = MagicMock()
        mock_doc.__len__ = MagicMock(return_value=page_count)
        fitz_mock.open.return_value = mock_doc
        mock_pix = MagicMock()
        mock_pix.tobytes.return_value = b"\x89PNG fake"
        mock_page.get_pixmap.return_value = mock_pix
        mock_page.rect = MagicMock(width=595, height=842)
        return mock_doc

    def test_t10_verify_skips_on_none_result(self):
        """T10c：_call_vision 回傳 None 時，verify() 整體不 crash，entity 無 second_verify。"""
        entity = _base_entity(has_review=True)
        self._make_mock_doc(page_count=2)
        with patch.object(self.v, "_call_vision", return_value=None):
            result = self.v.verify([entity])
        self.assertNotIn("second_verify", result[0])

    def test_t11_page_out_of_range_skips_gracefully(self):
        """T11：entity.page 超出 PDF 頁數時，該題跳過而非 crash，其他題正常處理。"""
        # page=5 but PDF only has 2 pages → should skip
        entity_oob  = _base_entity(page=5, has_review=True, question_no=99)
        entity_ok   = _base_entity(page=1, has_review=True, question_no=1)
        self._make_mock_doc(page_count=2)
        with patch.object(self.v, "_call_vision", return_value={
            "stem": "Vision 修正", "options": [], "confidence": 0.95, "changes": "test",
        }):
            result = self.v.verify([entity_oob, entity_ok])
        # out-of-range entity: no second_verify written
        self.assertNotIn("second_verify", result[0])
        # in-range entity: processed normally
        self.assertIn("second_verify", result[1])


# ─────────────────────────────────────────────────────────────────────────────
# 執行
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    loader  = unittest.TestLoader()
    loader.sortTestMethodsUsing = None  # 保持定義順序
    suite   = unittest.TestSuite()
    for cls in [
        TestSelectTargets,
        TestApply,
        TestRebuildOptionBlocks,
        TestVisionFailure,   # includes T11
    ]:
        suite.addTests(loader.loadTestsFromTestCase(cls))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
