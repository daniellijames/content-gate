"""Offline tests for contentgate.gate: the frozen report shape, severity
semantics, disabled rules, determinism, default message formats, and the
one-liner API. Everything runs against synthetic rule documents written to
a temp directory — no client content, no network.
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

import contentgate  # noqa: E402
from contentgate import Gate, gate_text, RulesError  # noqa: E402

# Verified against the frozen algorithm: grade ~= 6.67 (> 3 > 0), one sentence.
HIGH_GRADE_TEXT = (
    "The administrative committee presented comprehensive recommendations "
    "regarding the institutionalization of additional documentation procedures "
    "within the organization, and the representative members subsequently "
    "authorized significant modifications to the existing communication "
    "protocols during the approximately three-hour demonstration of the "
    "proposed investigation qualifications, while the independent evaluator "
    "emphasized the importance of consistent implementation."
)

CAT_MAT_TEXT = "The cat sat on the mat."


class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="contentgate-gate-")
        self.addCleanup(shutil.rmtree, self.tmpdir, True)
        self._counter = 0

    def make_rule(self, rule_id, check, severity=None, enabled=None,
                  message=None, **params):
        rule = {
            "id": rule_id,
            "name": "Rule " + rule_id,
            "description": "Synthetic test rule.",
            "check": check,
        }
        if severity is not None:
            rule["severity"] = severity
        if enabled is not None:
            rule["enabled"] = enabled
        if message is not None:
            rule["message"] = message
        rule.update(params)
        return rule

    def rules_path(self, rules):
        self._counter += 1
        path = os.path.join(self.tmpdir, "rules-%d.json" % self._counter)
        doc = {"version": 1, "defaults": {"severity": "warn"}, "rules": rules}
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        return path

    def gate_for(self, rules):
        return Gate.from_file(self.rules_path(rules))

    def report_for(self, rules, text, image_source=None):
        return self.gate_for(rules).run(text, image_source=image_source)

    # ------------------------------------------------------------------ #
    # frozen report shape
    # ------------------------------------------------------------------ #

    def test_report_exact_top_level_keys(self):
        rules = [self.make_rule("banned-word", "pattern",
                                patterns=[r"\bbadword\b"])]
        report = self.report_for(rules, "a badword appears")
        self.assertEqual(
            set(report),
            {"ok", "warnings", "blocks", "checks", "reading_level",
             "provenance", "summary"})

    def test_report_exact_subkeys(self):
        rules = [
            self.make_rule("banned-word", "pattern",
                           patterns=[r"\bbadword\b"]),
            self.make_rule("cta", "count", max_count=1,
                           patterns=[r"\bsign up\b", r"\bregister now\b"]),
            self.make_rule("reading", "reading_level", max_grade=50),
            self.make_rule("post-length", "length", min_chars=200),
            self.make_rule("ai-image", "provenance"),
        ]
        report = self.report_for(rules, "a badword appears and sign up now",
                                 image_source="generated")
        for rule_id, entry in report["checks"].items():
            with self.subTest(rule=rule_id):
                self.assertEqual(
                    set(entry), {"enabled", "hit", "severity", "detail"})
        self.assertTrue(report["warnings"])  # some rules must hit to be meaningful
        for entry in report["warnings"] + report["blocks"]:
            self.assertEqual(
                set(entry), {"id", "name", "severity", "message", "detail"})
        self.assertEqual(set(report["reading_level"]),
                         {"grade", "max_grade", "hit"})
        self.assertEqual(set(report["provenance"]), {"ai_images", "source"})
        self.assertEqual(
            set(report["summary"]),
            {"rules_total", "rules_active", "warnings", "blocks"})

    # ------------------------------------------------------------------ #
    # severity semantics
    # ------------------------------------------------------------------ #

    def test_warn_hits_never_flip_ok(self):
        rules = [self.make_rule("banned-word", "pattern",
                                patterns=[r"\bbadword\b"])]
        report = self.report_for(rules, "a badword appears")
        self.assertTrue(report["ok"])
        self.assertEqual(len(report["warnings"]), 1)
        self.assertEqual(report["blocks"], [])
        self.assertEqual(report["summary"]["warnings"], 1)
        self.assertEqual(report["summary"]["blocks"], 0)

    def test_block_hit_flips_ok_false(self):
        rules = [self.make_rule("forbidden-phrase", "pattern",
                                severity="block",
                                patterns=[r"\bforbidden phrase\b"])]
        report = self.report_for(rules, "a forbidden phrase appears")
        self.assertFalse(report["ok"])
        self.assertEqual(len(report["blocks"]), 1)
        self.assertEqual(report["warnings"], [])

    def test_ok_true_when_block_rule_present_but_unhit(self):
        rules = [
            self.make_rule("forbidden-phrase", "pattern", severity="block",
                           patterns=[r"\bforbidden phrase\b"]),
            self.make_rule("banned-word", "pattern",
                           patterns=[r"\bbadword\b"]),
        ]
        report = self.report_for(rules, "a badword appears")
        self.assertTrue(report["ok"])
        self.assertEqual(len(report["warnings"]), 1)
        self.assertEqual(report["blocks"], [])

    # ------------------------------------------------------------------ #
    # disabled rules
    # ------------------------------------------------------------------ #

    def test_disabled_rule_not_evaluated(self):
        rules = [self.make_rule("off", "pattern", enabled=False,
                                patterns=[r"\bbadword\b"])]
        report = self.report_for(rules, "a badword appears")
        entry = report["checks"]["off"]
        self.assertEqual(entry["enabled"], False)
        self.assertEqual(entry["hit"], False)
        self.assertEqual(report["warnings"], [])
        self.assertTrue(report["ok"])
        self.assertEqual(report["summary"]["rules_total"], 1)
        self.assertEqual(report["summary"]["rules_active"], 0)

    def test_disabled_rule_odd_params_never_error(self):
        # Would hit hard if evaluated (text far below min_chars).
        rules = [self.make_rule("off-len", "length", enabled=False,
                                min_chars=1000)]
        report = self.report_for(rules, "tiny")
        entry = report["checks"]["off-len"]
        self.assertEqual(entry["enabled"], False)
        self.assertEqual(entry["hit"], False)

    # ------------------------------------------------------------------ #
    # provenance key
    # ------------------------------------------------------------------ #

    def test_provenance_key_always_present(self):
        rules = [self.make_rule("banned-word", "pattern",
                                patterns=[r"\bbadword\b"])]
        # No provenance rule and no image_source:
        report = self.report_for(rules, "plain text")
        self.assertEqual(report["provenance"],
                         {"ai_images": None, "source": None})
        # With an image_source:
        report2 = self.report_for(rules, "plain text",
                                  image_source="catalogue")
        self.assertEqual(report2["provenance"],
                         {"ai_images": False, "source": "catalogue"})

    # ------------------------------------------------------------------ #
    # determinism
    # ------------------------------------------------------------------ #

    def test_determinism_same_gate_two_runs(self):
        rules = [
            self.make_rule("banned-word", "pattern",
                           patterns=[r"\bbadword\b"]),
            self.make_rule("cta", "count", max_count=1,
                           patterns=[r"\bsign up\b", r"\bregister now\b"]),
            self.make_rule("reading", "reading_level", max_grade=0),
            self.make_rule("post-length", "length", min_chars=200),
            self.make_rule("ai-image", "provenance"),
        ]
        gate = self.gate_for(rules)
        first = json.dumps(
            gate.run("a badword appears and sign up now",
                     image_source="generated"),
            sort_keys=True)
        second = json.dumps(
            gate.run("a badword appears and sign up now",
                     image_source="generated"),
            sort_keys=True)
        self.assertEqual(first, second)

    def test_determinism_fresh_gate_instances(self):
        rules = [self.make_rule("banned-word", "pattern",
                                patterns=[r"\bbadword\b"])]
        path = self.rules_path(rules)
        first = json.dumps(Gate.from_file(path).run("a badword appears"),
                           sort_keys=True)
        second = json.dumps(Gate.from_file(path).run("a badword appears"),
                            sort_keys=True)
        self.assertEqual(first, second)

    def test_gate_text_matches_gate_run(self):
        rules = [self.make_rule("banned-word", "pattern",
                                patterns=[r"\bbadword\b"])]
        path = self.rules_path(rules)
        expected = Gate.from_file(path).run("a badword appears",
                                            image_source="generated")
        self.assertEqual(
            gate_text("a badword appears", rules_path=path,
                      image_source="generated"),
            expected)
        self.assertEqual(
            gate_text("a badword appears", rules_path=path),
            Gate.from_file(path).run("a badword appears"))

    # ------------------------------------------------------------------ #
    # summary counts + finding order
    # ------------------------------------------------------------------ #

    def test_summary_counts_consistent(self):
        rules = [
            self.make_rule("block-one", "pattern", severity="block",
                           patterns=[r"\bforbidden phrase\b"]),
            self.make_rule("warn-one", "pattern", patterns=[r"\bbadword\b"]),
            self.make_rule("block-two", "pattern", severity="block",
                           patterns=[r"\bother phrase\b"]),
            self.make_rule("off", "pattern", enabled=False,
                           patterns=[r"\bbadword\b"]),
        ]
        text = "a forbidden phrase, a badword, and an other phrase"
        report = self.report_for(rules, text)
        summary = report["summary"]
        self.assertEqual(summary["rules_total"], 4)
        self.assertEqual(summary["rules_active"], 3)
        self.assertEqual(summary["warnings"], len(report["warnings"]))
        self.assertEqual(summary["blocks"], len(report["blocks"]))

    def test_findings_in_file_order(self):
        rules = [
            self.make_rule("block-one", "pattern", severity="block",
                           patterns=[r"\bforbidden phrase\b"]),
            self.make_rule("warn-one", "pattern", patterns=[r"\bbadword\b"]),
            self.make_rule("block-two", "pattern", severity="block",
                           patterns=[r"\bother phrase\b"]),
            self.make_rule("warn-two", "pattern", patterns=[r"\bnicephrase\b"]),
        ]
        text = ("a forbidden phrase, a badword, an other phrase, "
                "and a nicephrase")
        report = self.report_for(rules, text)
        self.assertEqual([e["id"] for e in report["blocks"]],
                         ["block-one", "block-two"])
        self.assertEqual([e["id"] for e in report["warnings"]],
                         ["warn-one", "warn-two"])

    # ------------------------------------------------------------------ #
    # default + custom messages
    # ------------------------------------------------------------------ #

    def test_default_message_pattern(self):
        rules = [self.make_rule("banned-word", "pattern",
                                patterns=[r"\bbadword\b"])]
        report = self.report_for(rules, "a badword appears")
        self.assertEqual(report["warnings"][0]["message"],
                         'matched: "badword"')

    def test_default_message_count(self):
        rules = [self.make_rule("cta", "count", max_count=1,
                                patterns=[r"\bsign up\b",
                                          r"\bregister now\b"])]
        report = self.report_for(rules, "sign up or register now")
        self.assertEqual(report["warnings"][0]["message"],
                         "2 distinct CTA families (max 1)")

    def test_default_message_length(self):
        rules = [self.make_rule("post-length", "length", min_chars=10,
                                max_chars=20)]
        report = self.report_for(rules, "xxxxx")
        self.assertEqual(report["warnings"][0]["message"],
                         "length 5 (min 10/max 20)")

    def test_default_message_length_single_bound(self):
        rules = [self.make_rule("post-length", "length", max_chars=20)]
        report = self.report_for(rules, "x" * 21)
        message = report["warnings"][0]["message"]
        self.assertTrue(message.startswith("length 21"))
        self.assertIn("max 20", message)

    def test_default_message_reading_level(self):
        rules = [self.make_rule("reading", "reading_level", max_grade=0)]
        report = self.report_for(rules, HIGH_GRADE_TEXT)
        message = report["warnings"][0]["message"]
        self.assertTrue(message.startswith("grade "))
        self.assertTrue(message.endswith("exceeds max 0"))

    def test_default_message_provenance(self):
        rules = [self.make_rule("ai-image", "provenance")]
        report = self.report_for(rules, "plain text",
                                 image_source="generated")
        self.assertEqual(report["warnings"][0]["message"],
                         "image source: generated (disclosure required)")

    def test_custom_message_used_verbatim(self):
        rules = [self.make_rule("banned-word", "pattern",
                                message="Custom warning text.",
                                patterns=[r"\bbadword\b"])]
        report = self.report_for(rules, "a badword appears")
        self.assertEqual(report["warnings"][0]["message"],
                         "Custom warning text.")

    # ------------------------------------------------------------------ #
    # reading_level key semantics
    # ------------------------------------------------------------------ #

    def test_reading_level_key_reflects_first_rule(self):
        rules = [
            self.make_rule("reading-first", "reading_level", max_grade=0),
            self.make_rule("reading-second", "reading_level", max_grade=3),
        ]
        report = self.report_for(rules, HIGH_GRADE_TEXT)
        self.assertEqual(report["reading_level"]["max_grade"], 0)
        self.assertTrue(report["reading_level"]["hit"])
        # Both rules are still evaluated as normal rules:
        self.assertTrue(report["checks"]["reading-first"]["hit"])
        self.assertTrue(report["checks"]["reading-second"]["hit"])
        self.assertEqual([e["id"] for e in report["warnings"]],
                         ["reading-first", "reading-second"])

    def test_reading_level_key_without_rule(self):
        rules = [self.make_rule("banned-word", "pattern",
                                patterns=[r"\bbadword\b"])]
        report = self.report_for(rules, CAT_MAT_TEXT)
        reading = report["reading_level"]
        self.assertIsNone(reading["max_grade"])
        self.assertFalse(reading["hit"])
        self.assertIsInstance(reading["grade"], float)

    def test_reading_level_key_empty_text(self):
        rules = [self.make_rule("reading", "reading_level", max_grade=0)]
        report = self.report_for(rules, "")
        self.assertIsNone(report["reading_level"]["grade"])
        self.assertFalse(report["reading_level"]["hit"])

    # ------------------------------------------------------------------ #
    # empty input + package exports
    # ------------------------------------------------------------------ #

    def test_empty_text_report(self):
        rules = [self.make_rule("banned-word", "pattern",
                                patterns=[r"\bbadword\b"])]
        report = self.report_for(rules, "")
        self.assertTrue(report["ok"])
        self.assertEqual(report["warnings"], [])
        self.assertEqual(report["blocks"], [])
        self.assertIsNone(report["reading_level"]["grade"])

    def test_package_exports_and_version(self):
        # Frozen: __init__ exports Gate, gate_text, RulesError;
        # __version__ = "1.0.0".
        self.assertTrue(callable(contentgate.Gate))
        self.assertTrue(callable(contentgate.gate_text))
        self.assertTrue(issubclass(contentgate.RulesError, Exception))
        self.assertEqual(contentgate.__version__, "1.0.0")
        self.assertIs(contentgate.Gate, Gate)
        self.assertIs(contentgate.gate_text, gate_text)
        self.assertIs(contentgate.RulesError, RulesError)


if __name__ == "__main__":
    unittest.main()