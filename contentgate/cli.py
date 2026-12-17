"""Command-line interface for contentgate."""

import argparse
import json
import sys
from pathlib import Path
from typing import Optional

from .gate import gate_text
from .rules import RulesError


def _print_report(report: dict) -> None:
    findings = {f["id"]: f for f in report["warnings"] + report["blocks"]}
    for rid in report["checks"]:
        if rid in findings:
            finding = findings[rid]
            message = " ".join(finding["message"].splitlines())
            print(f"{finding['severity'].upper()} {rid}: {message}")
    counts = report["summary"]
    if report["ok"]:
        print("GATE OK")
    else:
        print(f"GATE BLOCKED ({counts['blocks']} blocks, {counts['warnings']} warnings)")
    reading = report["reading_level"]
    grade = reading["grade"]
    grade_text = "n/a" if grade is None else f"{grade:.2f}"
    cap = reading["max_grade"]
    cap_text = "n/a" if cap is None else cap
    print(f"reading level: {grade_text} (max {cap_text})")
    image = report["provenance"]
    label = {True: "yes", False: "no", None: "unknown"}[image["ai_images"]]
    print(f"image source: {image['source']} (ai_images: {label})")


def main(argv: Optional[list[str]] = None) -> int:
    """Run the check command and return its process exit code."""
    parser = argparse.ArgumentParser(prog="contentgate", allow_abbrev=False)
    parser.add_argument("command", choices=["check"])
    parser.add_argument("text_file", type=Path)
    parser.add_argument("--rules", default="rules/default.json")
    parser.add_argument("--image-source")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        text = args.text_file.read_bytes().decode("utf-8")
        report = gate_text(text, args.rules, args.image_source)
    except (OSError, UnicodeError, RulesError) as exc:
        print("error:", " ".join(str(exc).splitlines()), file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, sort_keys=True, indent=2))
    else:
        _print_report(report)
    return 0 if report["ok"] else 1
