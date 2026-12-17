"""Offline tests for the five check kinds (pattern, count, length,
provenance, reading_level), exercised through the frozen public API.

checks.py does not expose frozen function signatures, so every behavior is
asserted through gate_text() report output with synthetic rule documents
written to a temp directory. All fixtures are generic; nothing here touches
any client content or the network.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from contentgate import gate_text  # noqa: E402

# Verified against the frozen algorithm: grade ~= 6.67 (3 < 6.67 < 15),
# 49 words, one sentence. Used to prove a reading-level rule can actually hit.
HIGH_GRADE_TEXT = (
    "The administrative committee presented comprehensive recommendations "
    "regarding the institutionalization of additional documentation procedures "
    "within the organization, and the representative members subsequently "
    "authorized significant modifications to the existing communication "
    "protocols during the approximately three-hour demonstration of the "
    "proposed investigation qualifications, while the independent evaluator "
    "emphasized the importance of consistent implementation."
)


class CheckBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="contentgate-checks-")
        self.addCleanup(shutil.rmtree, self.tmpdir, True)
        self._counter = 0

    def make_rule(self, rule_id, check, **params):
        rule = {
            "id": rule_id,
            "name": "Rule " + rule_id,
            "description": "Synthetic test rule.",
            "check": check,
        }
        rule.update(params)
        return rule

    def run_report(self, text, rules, image_source=None):
        """Write a synthetic rule document and return gate_text()'s report."""
        self._counter += 1
        path = os.path.join(self.tmpdir, "rules-%d.json" % self._counter)
        doc = {"version": 1, "defaults": {"severity": "warn"}, "rules": rules}
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        return gate_text(text, rules_path=path, image_source=image_source)

    # ------------------------------------------------------------------ #
    # pattern
    # ------------------------------------------------------------------ #

    def test_pattern_hit_and_clean_miss(self):
        rule = self.make_rule("banned-word", "pattern",
                              patterns=[r"\bbadword\b"])
        hit = self.run_report("This post mentions badword inline.", [rule])
        self.assertTrue(hit["checks"]["banned-word"]["hit"])
        self.assertEqual(len(hit["warnings"]), 1)
        self.assertEqual(hit["blocks"], [])
        self.assertTrue(hit["ok"])  # warn hits never flip ok
        miss = self.run_report("This post is perfectly ordinary.", [rule])
        self.assertFalse(miss["checks"]["banned-word"]["hit"])
        self.assertEqual(miss["warnings"], [])

    def test_pattern_case_insensitive_by_default(self):
        rule = self.make_rule("cta", "pattern", patterns=[r"\bbuy now\b"])
        report = self.run_report("BUY NOW TODAY", [rule])
        self.assertTrue(report["checks"]["cta"]["hit"])

    def test_pattern_case_insensitive_false(self):
        rule = self.make_rule("cta", "pattern", patterns=[r"\bbuy now\b"],
                              case_insensitive=False)
        upper = self.run_report("BUY NOW TODAY", [rule])
        self.assertFalse(upper["checks"]["cta"]["hit"])
        lower = self.run_report("buy now today", [rule])
        self.assertTrue(lower["checks"]["cta"]["hit"])

    def test_word_boundaries_requires_word_boundary(self):
        # Frozen acceptance case: pattern \bcat\b with word_boundaries true
        # matches "the cat" but not "catalog" (nor "cats").
        rule = self.make_rule("cat-rule", "pattern",
                              patterns=[r"\bcat\b"], word_boundaries=True)
        hit = self.run_report("the cat sat on the mat", [rule])
        self.assertTrue(hit["checks"]["cat-rule"]["hit"])
        for text in ("the catalog was updated", "the cats were playful"):
            with self.subTest(text=text):
                miss = self.run_report(text, [rule])
                self.assertFalse(miss["checks"]["cat-rule"]["hit"])

    # ------------------------------------------------------------------ #
    # count
    # ------------------------------------------------------------------ #

    def test_count_exactly_max_families_no_hit(self):
        rule = self.make_rule("cta-limit", "count", max_count=2,
                              patterns=[r"\bsign up\b", r"\bregister now\b",
                                        r"\bbook a free demo\b"])
        two = self.run_report("Sign up or register now for updates.", [rule])
        self.assertFalse(two["checks"]["cta-limit"]["hit"])

    def test_count_max_plus_one_families_hit(self):
        rule = self.make_rule("cta-limit", "count", max_count=2,
                              patterns=[r"\bsign up\b", r"\bregister now\b",
                                        r"\bbook a free demo\b"])
        three = self.run_report("Sign up, register now, and book a free demo.",
                                [rule])
        self.assertTrue(three["checks"]["cta-limit"]["hit"])

    def test_count_repeated_matches_one_family(self):
        # A family that matches several times still counts once.
        rule = self.make_rule("cta", "count", max_count=1, patterns=[r"\bbuy\b"])
        report = self.run_report("buy buy buy buy now", [rule])
        self.assertFalse(report["checks"]["cta"]["hit"])

    def test_count_two_patterns_two_families(self):
        # Family = pattern index: two different patterns that both match are
        # two distinct families, each counted once.
        rule = self.make_rule("cta", "count", max_count=1,
                              patterns=[r"\bsign up\b", r"\bregister now\b"])
        report = self.run_report("sign up or register now", [rule])
        self.assertTrue(report["checks"]["cta"]["hit"])

    # ------------------------------------------------------------------ #
    # length
    # ------------------------------------------------------------------ #

    def test_length_inclusive_bounds(self):
        rule = self.make_rule("post-length", "length", min_chars=10,
                              max_chars=20)
        for length, expect_hit in [(9, True), (10, False), (20, False),
                                   (21, True)]:
            with self.subTest(length=length):
                report = self.run_report("x" * length, [rule])
                self.assertEqual(report["checks"]["post-length"]["hit"],
                                 expect_hit)

    def test_length_single_bound(self):
        max_only = self.make_rule("len-max", "length", max_chars=20)
        self.assertTrue(
            self.run_report("x" * 21, [max_only])["checks"]["len-max"]["hit"])
        self.assertFalse(
            self.run_report("x" * 20, [max_only])["checks"]["len-max"]["hit"])
        min_only = self.make_rule("len-min", "length", min_chars=10)
        self.assertTrue(
            self.run_report("x" * 9, [min_only])["checks"]["len-min"]["hit"])
        self.assertFalse(
            self.run_report("x" * 10, [min_only])["checks"]["len-min"]["hit"])

    # ------------------------------------------------------------------ #
    # provenance
    # ------------------------------------------------------------------ #

    def test_provenance_source_mapping(self):
        # No provenance rule: the provenance key is still present and mapped.
        rule = self.make_rule("banned-word", "pattern",
                              patterns=[r"\bbadword\b"])
        cases = [("generated", True), ("catalogue", False), ("library", False),
                 ("client_media", False), ("none", False), (None, None)]
        for source, expected in cases:
            with self.subTest(source=source):
                report = self.run_report("clean text here", [rule],
                                         image_source=source)
                self.assertEqual(report["provenance"]["ai_images"], expected)
                self.assertEqual(report["provenance"]["source"], source)

    def test_provenance_rule_hits_only_on_generated(self):
        rule = self.make_rule("ai-image", "provenance")
        for source, expect_hit in [("generated", True), ("catalogue", False),
                                   ("library", False), (None, False)]:
            with self.subTest(source=source):
                report = self.run_report("clean text", [rule],
                                         image_source=source)
                self.assertEqual(report["checks"]["ai-image"]["hit"],
                                 expect_hit)

    # ------------------------------------------------------------------ #
    # reading_level
    # ------------------------------------------------------------------ #

    def test_reading_level_hit_above_max(self):
        # HIGH_GRADE_TEXT has grade ~= 6.67 (verified against the frozen
        # algorithm), so it exceeds max_grade 0 and max_grade 3.
        rule0 = self.make_rule("reading-0", "reading_level", max_grade=0)
        self.assertTrue(self.run_report(HIGH_GRADE_TEXT, [rule0])
                        ["checks"]["reading-0"]["hit"])
        rule3 = self.make_rule("reading-3", "reading_level", max_grade=3)
        self.assertTrue(self.run_report(HIGH_GRADE_TEXT, [rule3])
                        ["checks"]["reading-3"]["hit"])
        report = self.run_report(HIGH_GRADE_TEXT, [rule0])
        self.assertTrue(report["reading_level"]["hit"])

    def test_reading_level_no_hit_at_or_below_max(self):
        rule = self.make_rule("reading", "reading_level", max_grade=50)
        report = self.run_report(HIGH_GRADE_TEXT, [rule])
        self.assertFalse(report["checks"]["reading"]["hit"])
        # A negative grade (never clamped) never exceeds max_grade 0 either.
        simple = self.make_rule("reading-neg", "reading_level", max_grade=0)
        negative = self.run_report("The cat sat on the mat.", [simple])
        self.assertFalse(negative["checks"]["reading-neg"]["hit"])

    def test_reading_level_empty_text_no_hit(self):
        rule = self.make_rule("reading", "reading_level", max_grade=0)
        report = self.run_report("", [rule])
        self.assertIsNone(report["reading_level"]["grade"])
        self.assertFalse(report["checks"]["reading"]["hit"])

    # ------------------------------------------------------------------ #
    # detail evidence
    # ------------------------------------------------------------------ #

    def test_detail_carries_evidence(self):
        rule = self.make_rule("banned-word", "pattern",
                              patterns=[r"\bbadword\b"])
        report = self.run_report("a badword appears", [rule])
        detail = report["checks"]["banned-word"]["detail"]
        self.assertIsInstance(detail, str)
        self.assertNotEqual(detail, "")


if __name__ == "__main__":
    unittest.main()