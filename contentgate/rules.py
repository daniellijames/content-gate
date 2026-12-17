"""Validate version 1 rule files and prepare expressions for reuse."""

import json
import re
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Pattern


class RulesError(ValueError):
    """A rule file cannot be read or validated."""


@dataclass
class Rule:
    """A validated rule with defaults applied."""

    id: str
    name: str
    description: str
    check: str
    severity: str
    enabled: bool
    message: Optional[str]
    params: dict
    expressions: list[Pattern[str]] = field(default_factory=list, repr=False)


@dataclass
class RuleSet:
    """Ordered rules and their original JSON representation."""

    rules: list[Rule]
    defaults: dict
    _original: dict = field(repr=False)

    def to_dict(self) -> dict:
        """Return an independent copy preserving omitted fields."""
        return deepcopy(self._original)


_COMMON = {"id", "name", "check", "description", "severity", "enabled", "message"}


def _validate_params(rule: Rule) -> None:
    params = rule.params

    def require_int(key: str, minimum: int = 0) -> None:
        value = params.get(key)
        if type(value) is not int or value < minimum:
            raise RulesError(f"{rule.id}: {key} must be an integer >= {minimum}")

    if rule.check in ("pattern", "count"):
        patterns = params.get("patterns")
        if not isinstance(patterns, list) or not patterns:
            raise RulesError(f"{rule.id}: expected non-empty patterns list")
        for key in ("case_insensitive", "word_boundaries"):
            if key in params and not isinstance(params[key], bool):
                raise RulesError(f"{rule.id}: {key} must be boolean")
        flags = re.I if params.get("case_insensitive", True) else 0
        for index, pattern in enumerate(patterns):
            if not isinstance(pattern, str):
                raise RulesError(f"{rule.id}: patterns[{index}] must be a string")
            try:
                expression = re.compile(pattern, flags)
                if params.get("word_boundaries"):
                    expression = re.compile(rf"\b(?:{pattern})\b", flags)
                rule.expressions.append(expression)
            except (re.error, OverflowError, RecursionError) as exc:
                raise RulesError(f"{rule.id}: patterns[{index}]: {exc}") from exc
        if rule.check == "count":
            require_int("max_count", 1)
    elif rule.check == "length":
        if "min_chars" not in params and "max_chars" not in params:
            raise RulesError(f"{rule.id}: missing length bounds")
        for key in ("min_chars", "max_chars"):
            if key in params:
                require_int(key)
        if params.get("min_chars", 0) > params.get("max_chars", float("inf")):
            raise RulesError(f"{rule.id}: min_chars exceeds max_chars")
    elif rule.check == "reading_level" and "max_grade" in params:
        require_int("max_grade")


def load_rules(path: str) -> RuleSet:
    """Read UTF-8 JSON and raise RulesError for invalid files or rules."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        raise RulesError(f"{path}: {exc}") from exc
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise RulesError("version must be 1")
    defaults = data.get("defaults")
    if not isinstance(defaults, dict) or defaults.get("severity") not in ("warn", "block"):
        raise RulesError("defaults.severity must be warn or block")
    if not isinstance(data.get("rules"), list) or not data["rules"]:
        raise RulesError("rules must be a non-empty list")

    rules = []
    seen = set()
    for index, raw in enumerate(data["rules"]):
        if not isinstance(raw, dict):
            raise RulesError(f"rules[{index}] must be an object")
        rid = raw.get("id")
        if not isinstance(rid, str) or not re.fullmatch("[a-z0-9][a-z0-9-]{0,63}", rid):
            raise RulesError(f"rules[{index}]: invalid id {rid!r}")
        if rid in seen:
            raise RulesError(f"{rid}: duplicate id")
        seen.add(rid)
        if not isinstance(raw.get("name"), str) or not raw["name"].strip():
            raise RulesError(f"{rid}: missing or empty name")
        if raw.get("check") not in ("pattern", "count", "length", "reading_level", "provenance"):
            raise RulesError(f"{rid}: invalid check")
        severity = raw.get("severity", defaults["severity"])
        if severity not in ("warn", "block"):
            raise RulesError(f"{rid}: invalid severity")
        if not isinstance(raw.get("enabled", True), bool):
            raise RulesError(f"{rid}: enabled must be boolean")
        for key in ("message", "description"):
            if key in raw and not isinstance(raw[key], str):
                raise RulesError(f"{rid}: {key} must be a string")
        rule = Rule(rid, raw["name"], raw.get("description", ""), raw["check"],
                    severity, raw.get("enabled", True), raw.get("message"),
                    {k: v for k, v in raw.items() if k not in _COMMON})
        _validate_params(rule)
        rules.append(rule)
    return RuleSet(rules, defaults, data)
