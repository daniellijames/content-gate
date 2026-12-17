"""Offline tests for contentgate.rules: JSON schema validation and loading.

Every fixture here is synthetic and written to a temporary directory; the
suite never touches the network or any real content.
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

from contentgate.rules import RulesError, load_rules  # noqa: E402


def make_rule(rule_id="rule-one", check="pattern", **params):
    """Return a minimal valid rule dict carrying the given check params."""
    rule = {
        "id": rule_id,
        "name": "Rule " + rule_id,
        "description": "Synthetic test rule.",
        "check": check,
        "severity": "warn",
        "enabled": True,
    }
    rule.update(params)
    return rule


def make_doc(*rules, version=1, defaults=None):
    """Return a rule-set document wrapping the given rules."""
    return {
        "version": version,
        "defaults": defaults if defaults is not None else {"severity": "warn"},
        "rules": list(rules),
    }


class RulesLoadingTests(unittest.TestCase):
    """load_rules() accepts valid files and exposes the frozen attributes."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="contentgate-rules-")
        self.addCleanup(shutil.rmtree, self.tmpdir, True)

    def write_doc(self, doc, name="rules.json"):
        """Write a rules document into the temp dir and return its path."""
        path = os.path.join(self.tmpdir, name)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        return path

    def test_valid_file_loads(self):
        """A file with one rule of every check kind loads with frozen attrs."""
        rules = [
            make_rule("banned-word", patterns=[r"\bbadword\b"],
                      message="Bad word found."),
            make_rule("cta-limit", check="count", max_count=2,
                      patterns=[r"\bbuy\b", r"\bjoin\b"]),
            make_rule("reading", check="reading_level", max_grade=12),
            make_rule("post-length", check="length", min_chars=40,
                      max_chars=5000),
            make_rule("ai-image", check="provenance"),
        ]
        rule_set = load_rules(self.write_doc(make_doc(*rules)))
        self.assertEqual(len(rule_set.rules), 5)
        self.assertIsNotNone(rule_set.defaults)
        first = rule_set.rules[0]
        self.assertEqual(first.id, "banned-word")
        self.assertEqual(first.name, "Rule banned-word")
        self.assertEqual(first.description, "Synthetic test rule.")
        self.assertEqual(first.check, "pattern")
        self.assertEqual(first.severity, "warn")
        self.assertIs(first.enabled, True)
        self.assertEqual(first.message, "Bad word found.")
        self.assertIsInstance(first.params, dict)
        # params contents are not frozen by the spec; only the type is asserted.
        self.assertIsInstance(rule_set.rules[1].params, dict)

    def test_missing_id_raises(self):
        """A rule without an id is rejected with RulesError."""
        rule = make_rule("ok-one")
        del rule["id"]
        with self.assertRaises(RulesError):
            load_rules(self.write_doc(make_doc(rule), name="missing-id.json"))

    def test_duplicate_id_raises(self):
        """Two rules sharing an id are rejected with RulesError."""
        rules = [make_rule("dupe"), make_rule("dupe")]
        with self.assertRaises(RulesError):
            load_rules(self.write_doc(make_doc(*rules), name="dupe.json"))

    def test_invalid_regex_raises(self):
        """A pattern that does not compile is rejected with RulesError."""
        cases = [
            ("pattern", {"patterns": ["[unclosed"]}),
            ("count", {"max_count": 1, "patterns": ["(bad"]}),
        ]
        for check, extra in cases:
            with self.subTest(check=check):
                rule = make_rule("bad-regex", check=check, **extra)
                with self.assertRaises(RulesError):
                    load_rules(self.write_doc(make_doc(rule),
                                              name="bad-regex.json"))

    def test_unknown_check_kind_raises(self):
        """A check kind outside the frozen five is rejected."""
        for kind in ("vibes", "PATTERN", ""):
            with self.subTest(check=kind):
                rule = make_rule("odd-check", check=kind)
                with self.assertRaises(RulesError):
                    load_rules(self.write_doc(make_doc(rule),
                                              name="odd-check.json"))

    def test_count_max_zero_raises(self):
        """count rules need max_count >= 1; 0, -1 and strings are rejected."""
        for bad in (0, -1, "2"):
            with self.subTest(max_count=bad):
                rule = make_rule("cta", check="count", max_count=bad,
                                 patterns=[r"\bbuy\b"])
                with self.assertRaises(RulesError):
                    load_rules(self.write_doc(make_doc(rule), name="cta.json"))

    def test_length_no_bounds_raises(self):
        """A length rule without min_chars or max_chars is rejected."""
        rule = make_rule("post-length", check="length")
        with self.assertRaises(RulesError):
            load_rules(self.write_doc(make_doc(rule), name="length.json"))

    def test_length_min_greater_than_max_raises(self):
        """min_chars above max_chars is rejected; equal bounds are fine."""
        inverted = make_rule("post-length", check="length", min_chars=100,
                             max_chars=10)
        with self.assertRaises(RulesError):
            load_rules(self.write_doc(make_doc(inverted), name="inverted.json"))
        equal = make_rule("post-length", check="length", min_chars=10,
                          max_chars=10)
        rule_set = load_rules(self.write_doc(make_doc(equal),
                                             name="equal.json"))
        self.assertEqual(len(rule_set.rules), 1)

    def test_default_severity_applied(self):
        """A rule without severity inherits defaults.severity."""
        rule = make_rule("no-severity", check="provenance")
        del rule["severity"]
        rule_set = load_rules(self.write_doc(
            make_doc(rule, defaults={"severity": "block"}), name="d1.json"))
        self.assertEqual(rule_set.rules[0].severity, "block")
        explicit = make_rule("explicit", check="provenance",
                            severity="warn")
        rule_set = load_rules(self.write_doc(
            make_doc(explicit, defaults={"severity": "block"}),
            name="d2.json"))
        self.assertEqual(rule_set.rules[0].severity, "warn")

    def test_enabled_defaults_true(self):
        """A rule without an explicit enabled flag is enabled by default."""
        rule = make_rule("no-enabled", check="provenance")
        del rule["enabled"]
        rule_set = load_rules(self.write_doc(make_doc(rule), name="d3.json"))
        self.assertIs(rule_set.rules[0].enabled, True)

    def test_to_dict_round_trip(self):
        """to_dict() output reloads to an identical rule set (lossless)."""
        rules = [
            make_rule("banned-word", patterns=[r"\bbadword\b"],
                      message="Bad word found."),
            make_rule("cta", check="count", max_count=1,
                      patterns=[r"\bbuy\b"]),
            make_rule("off", patterns=[r"\bzzz\b"], enabled=False),
        ]
        path = self.write_doc(make_doc(*rules), name="rt-in.json")
        first = load_rules(path).to_dict()
        self.assertIsInstance(first, dict)
        self.assertEqual(first["version"], 1)
        self.assertEqual([r["id"] for r in first["rules"]],
                         ["banned-word", "cta", "off"])
        self.assertEqual([r["check"] for r in first["rules"]],
                         ["pattern", "count", "pattern"])
        path2 = self.write_doc(first, name="rt-out.json")
        second = load_rules(path2).to_dict()
        self.assertEqual(first, second)

    def test_bad_version_raises(self):
        """version must be exactly 1."""
        for bad in (2, 0):
            with self.subTest(version=bad):
                doc = make_doc(make_rule(), version=bad)
                with self.assertRaises(RulesError):
                    load_rules(self.write_doc(doc, name="ver-%s.json" % bad))

    def test_empty_rules_raises(self):
        """rules must be a non-empty list."""
        with self.assertRaises(RulesError):
            load_rules(self.write_doc(make_doc(), name="empty.json"))
        doc = make_doc(make_rule())
        doc["rules"] = "nope"
        with self.assertRaises(RulesError):
            load_rules(self.write_doc(doc, name="not-a-list.json"))

    def test_invalid_default_severity_raises(self):
        """defaults.severity must be warn or block."""
        for bad in ("critical", "WARN"):
            with self.subTest(severity=bad):
                doc = make_doc(make_rule(), defaults={"severity": bad})
                with self.assertRaises(RulesError):
                    load_rules(self.write_doc(doc, name="def-%s.json" % bad))

    def test_invalid_id_raises(self):
        """ids must match ^[a-z0-9][a-z0-9-]*$ and stay within 64 chars."""
        for bad in ("Bad-Id", "-lead", "", "x" * 65):
            with self.subTest(id=bad):
                rule = make_rule(bad)
                with self.assertRaises(RulesError):
                    load_rules(self.write_doc(make_doc(rule), name="id.json"))
        rule_set = load_rules(self.write_doc(
            make_doc(make_rule("x" * 64, check="provenance")),
            name="id-ok.json"))
        self.assertEqual(len(rule_set.rules), 1)

    def test_invalid_patterns_raises(self):
        """patterns must be a non-empty list of strings."""
        for bad in ([], "buy now", [1, 2], [None]):
            with self.subTest(patterns=bad):
                rule = make_rule("p", patterns=bad)
                with self.assertRaises(RulesError):
                    load_rules(self.write_doc(make_doc(rule), name="pat.json"))

    def test_invalid_scalar_fields_raise(self):
        """name/severity/enabled/message must respect their frozen types."""
        rule = make_rule("n")
        rule["name"] = ""
        cases = [
            ("name-empty", rule),
            ("severity", make_rule("s", severity="fatal")),
            ("enabled", make_rule("e", enabled="yes")),
            ("message", make_rule("m", message=42)),
        ]
        for label, rule in cases:
            with self.subTest(field=label):
                with self.assertRaises(RulesError):
                    load_rules(self.write_doc(make_doc(rule),
                                              name="scalar.json"))

    def test_invalid_numeric_params_raise(self):
        """Numeric check params must be ints within their frozen ranges."""
        cases = [
            ("max_grade-neg",
             make_rule("r", check="reading_level", max_grade=-1)),
            ("max_grade-str",
             make_rule("r", check="reading_level", max_grade="12")),
            ("min-chars-neg",
             make_rule("l", check="length", min_chars=-1)),
            ("max-chars-str",
             make_rule("l", check="length", max_chars="50")),
            ("max-count-str",
             make_rule("c", check="count", max_count="2",
                       patterns=[r"\bbuy\b"])),
        ]
        for label, rule in cases:
            with self.subTest(param=label):
                with self.assertRaises(RulesError):
                    load_rules(self.write_doc(make_doc(rule), name="num.json"))
        # reading_level without max_grade is valid: it defaults to 12.
        rule_set = load_rules(self.write_doc(
            make_doc(make_rule("r", check="reading_level")),
            name="num-ok.json"))
        self.assertEqual(len(rule_set.rules), 1)


if __name__ == "__main__":
    unittest.main()