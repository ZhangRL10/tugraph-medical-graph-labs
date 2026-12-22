"""离线自检。需要与实验三一致的 internal.csv，不调用模型、网络或数据库。"""

import csv
import unittest
from collections import Counter
from unittest.mock import patch

import auto_corpus as ac


class TitleRuleTests(unittest.TestCase):
    def test_aliases_and_longest_match(self):
        sample = ac.predict("原发性高血压病、头疼及头痛")
        self.assertEqual(sample["entities"], [("原发性高血压", "Disease"), ("头痛", "Symptom")])
        self.assertEqual(sample["relations"], [("原发性高血压", "MENTIONS_SYMPTOM", "头痛")])
        self.assertEqual(ac.normalize(" 肝功 "), "肝功能")
        self.assertEqual(ac.normalize("ｂ超"), "B超")

    def test_multi_disease_and_unlinked(self):
        for sample in ("胃炎和胃溃疡、胃胀", "胃镜", "糖尿病", "头晕、头疼", ""):
            with self.subTest(sample=sample):
                self.assertFalse(ac.predict(sample)["relations"])

    def test_drug_question_only(self):
        self.assertFalse(ac.predict("糖尿病和胰岛素")["relations"])
        self.assertEqual(ac.predict("糖尿病和胰岛素有关吗")["relations"],
                         [("糖尿病", "ASKS_ABOUT", "胰岛素")])

    def test_disease_string_inside_test_or_product(self):
        for sample in ("乙肝表面抗体", "乙肝两对半", "乙肝疫苗发热", "感冒药和头痛"):
            with self.subTest(sample=sample):
                self.assertFalse(ac.predict(sample)["relations"])

    def test_exam_is_a_mention(self):
        self.assertEqual(ac.predict("胃镜检查与慢性胃炎")["relations"],
                         [("慢性胃炎", "MENTIONS_EXAM", "胃镜")])

    def test_title_allowlist(self):
        for extra in ("姓名某某", "某某医院", "电话123", "id@example.test", "17岁", "某市某区"):
            with self.subTest(extra=extra):
                self.assertFalse(ac._allowed(ac.clean(extra + "高血压头疼怎么办")))
        self.assertTrue(ac._allowed(ac.clean("请问胃镜检查和慢性胃炎有关吗？")))

    def test_invalid_checksum(self):
        with patch.object(ac, "RAW") as fake:
            fake.read_bytes.return_value = b"invalid snapshot"
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                ac.extract()


class SnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records, cls.stats = ac.extract()

    def test_selection_accounting(self):
        s = self.stats
        self.assertEqual((s["raw_rows"], s["eligible_count"], s["selected_count"]), (7644, 217, 210))
        self.assertEqual(len(self.records) + sum(s["filters"].values()), s["raw_rows"])
        self.assertEqual(len(self.records) + s["filters"]["stratum_limit"], s["eligible_count"])
        self.assertEqual(len(s["department_counts"]), 8)
        self.assertEqual(sum(s["department_counts"].values()), len(self.records))

    def test_mapping_to_local_titles(self):
        with ac.RAW.open(encoding="gb18030", newline="") as source:
            titles = [ac.clean(row["title"]) for row in csv.DictReader(source)]
        seen = set()
        for code, item in self.records.items():
            self.assertRegex(code, r"^A\d{4}$")
            text = item["text"]
            self.assertTrue(text == titles[int(code[1:]) - 1], code)
            self.assertTrue(ac._allowed(text) and len(text) <= ac.MAX_LENGTH, code)
            key = text.strip(ac.PUNCTUATION)
            self.assertFalse(key in seen, code)
            seen.add(key)

    def test_relation_schema_and_quotas(self):
        entities, triples, quota = set(), [], Counter()
        for code, item in self.records.items():
            fields = set(item["entities"])
            self.assertEqual(sum(kind == "Disease" for _, kind in fields), 1, code)
            self.assertTrue(item["relations"], code)
            for subject, rel, obj in item["relations"]:
                self.assertIn((subject, "Disease"), fields)
                self.assertIn((obj, ac.TARGET[rel]), fields)
            quota.update({(d, r) for d, r, _ in item["relations"]})
            entities.update(fields)
            triples.extend(item["relations"])
        self.assertLessEqual(max(quota.values()), 25)
        self.assertEqual(Counter(k for _, k in entities), self.stats["entity_counts"])
        self.assertEqual(Counter(r for _, r, _ in triples), self.stats["relation_counts"])
        self.assertEqual((len(entities), len(triples), len(set(triples))), (123, 228, 139))


if __name__ == "__main__":
    unittest.main()
