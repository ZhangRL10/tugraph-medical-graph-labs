"""Check the intervention: model choice matters, and a rule hit avoids inference."""
import json
import unittest
from unittest.mock import patch, Mock

from adaptive import adaptive_answer
from auto_graph import GRAPH
from auto_qa import answer

EXAM = "癫痫相关标题出现了哪些检查？"
INDIRECT = "有些人问乙肝时会把自己哪里难受也写进题目里，具体都写过什么？"


def selection(target, form="列举"):
    return json.dumps({"对象": target, "形式": form}), {"total_tokens": 32}


class SemanticTest(unittest.TestCase):
    def setUp(self):
        self.db = Mock(graph=GRAPH)
        self.db.query.return_value = []

    def test_route_overrides_no_model_decisions(self):
        # A counterfactual change to the prediction alone must alter the executed query.
        with patch("semantic.chat", side_effect=[selection("症状"), selection("检查", "计数")]):
            first, second = (answer(self.db, EXAM, "semantic") for _ in range(2))
            self.assertIn("MENTIONS_SYMPTOM", first["query"])
            self.assertIn("MENTIONS_EXAM", second["query"])
            self.assertIn("count(DISTINCT n.name)", second["query"])

    def test_invalid_prediction_is_not_an_abstention(self):
        with patch("semantic.chat", return_value=selection("疾病")):
            with self.assertRaises(ValueError):
                answer(self.db, EXAM, "semantic")
            self.db.query.assert_not_called()

    def test_no_call_on_supported_rule_or_empty_result(self):
        with patch("semantic.chat") as model:
            response = adaptive_answer(self.db, EXAM)
            self.assertEqual(response["route"], "rule")
            self.assertEqual(response["rows"], [])
            model.assert_not_called()

    def test_no_guess_on_missing_or_ambiguous_anchor(self):
        with patch("semantic.chat") as model:
            for text in ("有哪些病？", "糖尿病和乙肝有哪些症状？", "感冒治疗方案"):
                result = adaptive_answer(self.db, text)
                self.assertEqual(result["route"], "blocked")
                self.assertEqual(result["status"], "abstain")
            model.assert_not_called()
            self.db.query.assert_not_called()

    def test_model_used_on_unresolved_intent(self):
        with patch("semantic.chat", return_value=selection("症状")) as model:
            out = adaptive_answer(self.db, INDIRECT)
            self.assertEqual(out["route"], "model")
            self.assertEqual(out["decision"], "列举症状")
            self.assertIn("MENTIONS_SYMPTOM", out["query"])
            model.assert_called_once()

    def test_model_refusal_does_not_trigger_query(self):
        with patch("semantic.chat", return_value=selection("不支持")):
            result = adaptive_answer(self.db, INDIRECT)
            self.assertEqual(result["status"], "abstain")
            self.assertTrue(result["usage"])
            self.db.query.assert_not_called()

    def test_semantic_path_requires_both_sources(self):
        with patch("semantic.chat", return_value=selection("检查")):
            response = answer(self.db, "头晕牵涉的病名对应哪些项目？", "semantic")
            self.assertIn("r.qa_id,h.qa_id", response["query"])


if __name__ == "__main__":
    unittest.main()
