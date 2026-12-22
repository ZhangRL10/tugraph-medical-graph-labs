"""Offline tests. Model calls and TuGraph are isolated, raw rows stay local."""
import json
import unittest
from unittest.mock import Mock, patch

import auto_graph
import auto_qa
import benchmark
from audit_model import decode


class AutomaticQuestionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records, cls.stats = auto_graph.extract()
        cls.cases = {c["id"]: c for c in benchmark.load_cases(cls.records)}

    def test_counts_and_frozen_identity(self):
        quality = json.loads(auto_graph.QUALITY.read_text(encoding="utf8"))
        tables = auto_graph.project(self.records)
        self.assertEqual(auto_graph.count_graph(tables), quality["graph"])
        audit = json.loads((auto_graph.HERE / "auto_audit.json").read_text(encoding="utf8"))
        calculated = auto_graph.calculate(tables, self.records, self.stats, audit)
        self.assertEqual(calculated["quality"], quality["quality"])
        self.assertEqual(calculated["graph_sha256"], quality["graph_sha256"])
        self.assertEqual(calculated["retained_audit"], quality["retained_audit"])

    def test_bad_endpoint_cannot_enter_graph(self):
        copied = self.records.copy()
        copied["A0001"] = dict(copied["A0001"], entities=[])
        with self.assertRaises(ValueError):
            auto_graph.project(copied)

    def test_do_not_ingest_into_reference_graph(self):
        db = Mock(graph="medical_dialogue_lab03")
        with self.assertRaises(ValueError):
            auto_graph.build(db, self.records)
        db.schema.assert_not_called()

    def test_join_needs_both_evidence_ids(self):
        q = self.cases["M02"]
        self.assertEqual(q["expected"], [["心电图", "A1549", "A0015"], ["血压测定", "A1212", "A0015"]])
        partial = {"status": "executed", "rows": [r[:2] for r in q["expected"]]}
        self.assertFalse(benchmark.score(q, partial))
        self.assertTrue(benchmark.score(q, dict(partial, rows=q["expected"][::-1])))

    def test_count_is_not_number_of_evidence_rows(self):
        self.assertEqual(self.cases["C04"]["expected"], [[3]])
        self.assertGreater(len(self.cases["E02"]["expected"]), 3)

    def test_empty_or_error_does_not_count_as_abstention(self):
        for state in ("rejected", "executed"):
            self.assertFalse(benchmark.score(self.cases["U01"], dict(status=state, rows=[])))
        self.assertTrue(benchmark.score(self.cases["U01"], dict(status="abstain", rows=[])))

    def test_no_model_or_db_for_out_of_scope_request(self):
        db = Mock(graph=auto_graph.GRAPH)
        with patch("auto_qa.chat") as model:
            self.assertEqual(auto_qa.answer(db, "高血压应该挂什么科？")["status"], "abstain")
            model.assert_not_called()
        db.query.assert_not_called()

    def test_reject_unknown_projection(self):
        db = Mock(graph=auto_graph.GRAPH)
        self.assertEqual(auto_qa.execute(db, "MATCH (a:Other) RETURN a.name")["status"], "rejected")
        db.query.assert_not_called()

    def test_generation_and_replay_share_intent(self):
        db = Mock(graph=auto_graph.GRAPH)
        db.query.return_value = [["脑电图", "A0322"]]
        with patch("auto_qa.chat", return_value=('{"intent":"symptoms"}', {"total_tokens": 5})) as model:
            response = auto_qa.answer(db, "癫痫出现哪些检查？", interactive=False)
            replay = benchmark.no_hint(db, "癫痫出现哪些检查？", response)
            self.assertTrue(response["corrected"])
            self.assertIn("MENTIONS_EXAM", response["query"])
            self.assertIn("MENTIONS_SYMPTOM", replay["query"])
            model.assert_called_once()

    def test_model_cannot_add_unsupported_word(self):
        obj = dict(diseases=["癫痫"], exams=["不存在的词"], symptoms=[], drugs=[])
        result = decode("癫痫", json.dumps(obj))
        self.assertEqual(result, dict(entities=[("癫痫", "Disease")], relations=[]))

    def test_full_rule_control_never_calls_model(self):
        with patch("auto_qa.chat") as model:
            for q in self.cases.values():
                _, usage, _ = auto_qa.plan(q["question"], "cues_only")
                self.assertFalse(usage)
            model.assert_not_called()

    def test_paraphrases_reuse_their_original_answer_sets(self):
        from robustness import pair_cases

        variants = pair_cases(list(self.cases.values()))
        self.assertEqual(len(variants), 21)
        for pair in variants:
            old = self.cases[pair["id"]]
            self.assertNotEqual(pair["question"], old["question"])
            self.assertEqual(pair["expected"], old["expected"])

    def test_interactive_list_cannot_become_global_count(self):
        db = Mock(graph=auto_graph.GRAPH)
        count = "MATCH (d:Disease)-[:MENTIONS_SYMPTOM]->(s:Symptom) RETURN count(DISTINCT s.name)"
        with patch("auto_qa.chat", return_value=(count, {"total_tokens": 20})):
            out = auto_qa.answer(db, "癫痫问答记录里描述了哪些表现？", "schema")
            self.assertEqual(out["status"], "rejected")
        db.query.assert_not_called()


if __name__ == "__main__":
    unittest.main()
