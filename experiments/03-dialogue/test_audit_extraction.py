"""Isolated scorer checks. The placeholders here are never part of the 80 records."""

import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import audit_extraction as audit


class ScorerTests(unittest.TestCase):
    def setUp(self):
        self.pair = {
            "entities": [("D", "Disease"), ("S", "Symptom")],
            "relations": [("D", "MENTIONS_SYMPTOM", "S")],
        }
        self.empty = {"entities": [], "relations": []}
        self.rows = [
            {"record": 10, "group": "symptom", **self.pair},
            {"record": 20, "group": "symptom", **self.pair},
            {"record": 30, "group": "no_disease", **self.empty},
        ]
        self.titles = {10: "sample-one", 20: "sample-two", 30: "sample-three"}

    def test_source_record_is_part_of_the_key(self):
        # The same tuple recovered from a different record does not cancel a miss.
        wrong = {10: self.pair, 20: self.empty, 30: self.pair}
        result = audit._score(self.rows, wrong.__getitem__, str)
        m = result["metrics"]["relations"]
        self.assertEqual((m["tp"], m["fp"], m["fn"], m["f1"]), (1, 1, 1, 0.5))
        self.assertEqual(result["summary"]["positive_without_relation"], 1)
        self.assertEqual(result["summary"]["negative_with_relation"], 1)

    def test_relation_direction_and_entity_duplicates(self):
        reversed_pair = {
            "entities": self.pair["entities"] * 2,
            "relations": [("S", "MENTIONS_SYMPTOM", "D")],
        }
        result = audit._score(self.rows[:1], lambda i: reversed_pair, str)
        self.assertEqual(result["metrics"]["entities"]["tp"], 2)
        self.assertEqual(result["metrics"]["relations"]["f1"], 0)
        self.assertEqual(result["summary"]["exact_records"]["joint"], 0)

    def test_same_aliases_and_denominator_for_both_sources(self):
        aliases = {
            "entities": [("d", "Disease"), ("S", "Symptom")],
            "relations": [("d", "MENTIONS_SYMPTOM", "S")],
        }
        supplied = {10: aliases, 20: self.pair, 30: self.empty}
        local = {self.titles[i]: result for i, result in supplied.items()}
        module = SimpleNamespace(predict=local.__getitem__, normalize=str.upper)
        data = (self.rows, self.titles, "offline")
        with patch.object(audit, "_load", return_value=data), patch.dict(
            sys.modules, {"auto_corpus": module}
        ):
            result = audit.evaluate()
            self.assertEqual(result, audit.evaluate(supplied))
            self.assertEqual(result["summary"]["exact_records"]["joint"], 3)
            for title in self.titles.values():
                self.assertNotIn(title, json.dumps(result))
            with self.assertRaisesRegex(ValueError, "Missing predictions"):
                audit.evaluate({10: aliases})


if __name__ == "__main__":
    unittest.main()
