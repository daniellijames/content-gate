"""Offline CLI tests: run `python3 -m contentgate` via subprocess (local
only — never any remote service) against synthetic fixture files written
into tempfile.mkdtemp(). Exit codes 0/1/2 and the frozen output lines are
asserted exactly as SPEC.md freezes them.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from contentgate import gate_text  # noqa: E402

CLEAN_TEXT = "This is a perfectly ordinary sentence with no issues at all."
WARN_TEXT = "This post contains a badword somewhere in it."
BLOCK_TEXT = "This post contains a forbidden phrase and a badword."

BANNED_WORD_RULE = {
    "id": "banned-word",
    "name": "Banned word",
    "description": "Synthetic banned-word detector.",
    "check": "pattern",
    "severity": "warn",
    "enabled": True,
    "message": "Synthetic banned word found.",
    "patterns": ["\\bbadword\\b"],
}

OK_RULES = {
    "version": 1,
    "defaults": {"severity": "warn"},
    "rules": [
        BANNED_WORD_RULE,
        {
            "id": "reading-level",
            "name": "Reading level",
            "description": "Copy must stay at or below the configured grade.",
            "check": "reading_level",
            "max_grade": 12,
            "severity": "warn",
            "enabled": True,
        },
    ],
}

BLOCK_RULES = {
    "version": 1,
    "defaults": {"severity": "warn"},
    "rules": [
        {
            "id": "forbidden-phrase",
            "name": "Forbidden phrase",
            "description": "Synthetic forbidden-phrase detector.",
            "check": "pattern",
            "severity": "block",
            "enabled": True,
            "message": "Forbidden phrase used.",
            "patterns": ["\\bforbidden phrase\\b"],
        },
        BANNED_WORD_RULE,
    ],
}


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="contentgate-cli-")
        self.addCleanup(shutil.rmtree, self.tmpdir, True)
        self.rules_ok = self._write_json("rules-ok.json", OK_RULES)
        self.rules_block = self._write_json("rules-block.json", BLOCK_RULES)
        self.text_clean = self._write_text("clean.txt", CLEAN_TEXT)
        self.text_warn = self._write_text("warn.txt", WARN_TEXT)
        self.text_block = self._write_text("block.txt", BLOCK_TEXT)

    def _write_json(self, name, doc):
        path = os.path.join(self.tmpdir, name)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        return path

    def _write_text(self, name, text):
        path = os.path.join(self.tmpdir, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def run_cli(self, args, cwd=None):
        env = os.environ.copy()
        env["PYTHONPATH"] = _REPO_ROOT
        return subprocess.run(
            [sys.executable, "-m", "contentgate"] + args,
            cwd=cwd if cwd is not None else _REPO_ROOT,
            capture_output=True, text=True, timeout=120, env=env)

    # ------------------------------------------------------------------ #
    # exit codes 0/1 + default output lines
    # ------------------------------------------------------------------ #

    def test_ok_fixture_exit_zero(self):
        proc = self.run_cli(["check", self.text_clean,
                             "--rules", self.rules_ok])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("GATE OK", proc.stdout)
        self.assertNotIn("WARN", proc.stdout)
        self.assertNotIn("BLOCK", proc.stdout)

    def test_warn_fixture_exit_zero_with_finding_line(self):
        proc = self.run_cli(["check", self.text_warn,
                             "--rules", self.rules_ok])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("WARN banned-word: Synthetic banned word found.",
                      proc.stdout)
        self.assertIn("GATE OK", proc.stdout)

    def test_blocked_fixture_exit_one(self):
        proc = self.run_cli(["check", self.text_block,
                             "--rules", self.rules_block])
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn("BLOCK forbidden-phrase: Forbidden phrase used.",
                      proc.stdout)
        self.assertIn("WARN banned-word: Synthetic banned word found.",
                      proc.stdout)
        self.assertIn("GATE BLOCKED (1 blocks, 1 warnings)", proc.stdout)

    def test_default_output_reading_and_image_lines(self):
        proc = self.run_cli(["check", self.text_clean,
                             "--rules", self.rules_ok])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("reading level:", proc.stdout)
        self.assertIn("(max 12)", proc.stdout)
        self.assertIn("ai_images: unknown", proc.stdout)

    # ------------------------------------------------------------------ #
    # exit code 2 paths
    # ------------------------------------------------------------------ #

    def test_missing_rules_file_exit_two(self):
        missing = os.path.join(self.tmpdir, "no-such-rules.json")
        proc = self.run_cli(["check", self.text_clean, "--rules", missing])
        self.assertEqual(proc.returncode, 2)
        lines = [line for line in proc.stderr.splitlines() if line.strip()]
        self.assertEqual(len(lines), 1)  # frozen: one-line error on stderr

    def test_invalid_rules_file_exit_two(self):
        path = self._write_json(
            "bad-rules.json",
            {"version": 99, "defaults": {"severity": "warn"}, "rules": []})
        proc = self.run_cli(["check", self.text_clean, "--rules", path])
        self.assertEqual(proc.returncode, 2)

    def test_missing_text_file_exit_two(self):
        missing = os.path.join(self.tmpdir, "no-such-text.txt")
        proc = self.run_cli(["check", missing, "--rules", self.rules_ok])
        self.assertEqual(proc.returncode, 2)

    def test_unknown_flag_exit_two(self):
        proc = self.run_cli(["check", self.text_clean,
                             "--rules", self.rules_ok, "--bogus"])
        self.assertEqual(proc.returncode, 2)

    def test_invalid_utf8_text_file_exit_two(self):
        path = os.path.join(self.tmpdir, "not-utf8.txt")
        with open(path, "wb") as fh:
            fh.write(b"\xff\xfe\x00not valid utf-8")
        proc = self.run_cli(["check", path, "--rules", self.rules_ok])
        self.assertEqual(proc.returncode, 2)

    def test_no_arguments_exit_two(self):
        proc = self.run_cli([])
        self.assertEqual(proc.returncode, 2)

    def test_default_rules_resolved_relative_to_cwd(self):
        # cwd (the temp dir) has no rules/default.json, so the default
        # --rules path cannot be found -> exit 2, even though the package
        # itself is importable via PYTHONPATH.
        proc = self.run_cli(["check", self.text_clean], cwd=self.tmpdir)
        self.assertEqual(proc.returncode, 2)

    # ------------------------------------------------------------------ #
    # --json + --image-source
    # ------------------------------------------------------------------ #

    def test_json_output_matches_gate_report(self):
        proc = self.run_cli(["check", self.text_clean,
                             "--rules", self.rules_ok, "--json"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        expected = gate_text(CLEAN_TEXT, rules_path=self.rules_ok)
        self.assertEqual(json.loads(proc.stdout), expected)
        self.assertEqual(proc.stdout.strip(),
                         json.dumps(expected, sort_keys=True, indent=2))

    def test_image_source_generated_in_json_report(self):
        proc = self.run_cli(["check", self.text_clean,
                             "--rules", self.rules_ok, "--json",
                             "--image-source", "generated"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["provenance"],
                         {"ai_images": True, "source": "generated"})

    def test_image_source_output_lines(self):
        proc = self.run_cli(["check", self.text_clean,
                             "--rules", self.rules_ok,
                             "--image-source", "generated"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("image source: generated (ai_images: yes)",
                      proc.stdout)
        proc2 = self.run_cli(["check", self.text_clean,
                              "--rules", self.rules_ok,
                              "--image-source", "catalogue"])
        self.assertEqual(proc2.returncode, 0, proc2.stderr)
        self.assertIn("ai_images: no", proc2.stdout)


if __name__ == "__main__":
    unittest.main()