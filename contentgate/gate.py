"""Assemble deterministic compliance reports."""

from typing import Optional

from .checks import evaluate, provenance
from .reading import flesch_kincaid_grade
from .rules import RuleSet, load_rules


class Gate:
    """A reusable gate backed by validated rules."""

    def __init__(self, rules: RuleSet) -> None:
        """Use the supplied rules in file order."""
        self.rules = rules

    @classmethod
    def from_file(cls, rules_path: str) -> "Gate":
        """Build a gate from a JSON file."""
        return cls(load_rules(rules_path))

    def run(self, text: str, image_source: Optional[str] = None) -> dict:
        """Evaluate all enabled rules and collect evidence by severity."""
        grade = flesch_kincaid_grade(text)
        reading = {"grade": grade, "max_grade": None, "hit": False}
        checks = {}
        warnings = []
        blocks = []
        active = 0
        for rule in self.rules.rules:
            hit, detail = False, ""
            if rule.enabled:
                active += 1
                hit, detail = evaluate(rule, text, grade, image_source)
            checks[rule.id] = {
                "enabled": rule.enabled, "hit": hit,
                "severity": rule.severity, "detail": detail,
            }
            if rule.check == "reading_level" and reading["max_grade"] is None:
                reading.update(max_grade=rule.params.get("max_grade", 12), hit=hit)
            if hit:
                findings = blocks if rule.severity == "block" else warnings
                findings.append({
                    "id": rule.id, "name": rule.name, "severity": rule.severity,
                    "message": rule.message if rule.message is not None else detail,
                    "detail": detail,
                })
        return {
            "ok": not blocks, "warnings": warnings, "blocks": blocks, "checks": checks,
            "reading_level": reading,
            "provenance": {"ai_images": provenance(image_source), "source": image_source},
            "summary": {
                "rules_total": len(checks), "rules_active": active,
                "warnings": len(warnings), "blocks": len(blocks),
            },
        }


def gate_text(text: str, rules_path: str, image_source: Optional[str] = None) -> dict:
    """Load rules and evaluate a single input."""
    return Gate.from_file(rules_path).run(text, image_source)
