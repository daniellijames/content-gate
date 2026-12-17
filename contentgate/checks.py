"""Rule evaluations return a hit flag and evidence."""

from typing import Optional

from .rules import Rule


def provenance(source: Optional[str]) -> Optional[bool]:
    """Classify known image sources, preserving unknown provenance."""
    if source == "generated":
        return True
    if source in ("catalogue", "library", "client_media", "none"):
        return False
    return None


def pattern(rule: Rule, text: str) -> tuple[bool, str]:
    """Report the first non-empty match in pattern order."""
    for expression in rule.expressions:
        match = expression.search(text)
        if match and match.group():
            return True, f'matched: "{match.group()}"'
    return False, ""


def count(rule: Rule, text: str) -> tuple[bool, str]:
    """Count each matching family once (a family matches only on a
    non-empty match — a zero-width pattern never counts)."""
    total = 0
    for expression in rule.expressions:
        match = expression.search(text)
        if match and match.group():
            total += 1
    limit = rule.params["max_count"]
    return total > limit, f"{total} distinct CTA families (max {limit})"


def length(rule: Rule, text: str) -> tuple[bool, str]:
    """Check inclusive character limits."""
    size = len(text)
    bounds = []
    hit = False
    if "min_chars" in rule.params:
        minimum = rule.params["min_chars"]
        bounds.append(f"min {minimum}")
        hit = size < minimum
    if "max_chars" in rule.params:
        maximum = rule.params["max_chars"]
        bounds.append(f"max {maximum}")
        hit = hit or size > maximum
    return hit, f"length {size} ({'/'.join(bounds)})"


def reading_level(rule: Rule, grade: Optional[float]) -> tuple[bool, str]:
    """Compare the unrounded grade with this rule's threshold."""
    limit = rule.params.get("max_grade", 12)
    if grade is not None and grade > limit:
        return True, f"grade {grade} exceeds max {limit}"
    return False, f"grade {grade} (max {limit})"


def evaluate(rule: Rule, text: str, grade: Optional[float],
             source: Optional[str]) -> tuple[bool, str]:
    """Evaluate one active rule using shared input measurements."""
    if rule.check == "reading_level":
        return reading_level(rule, grade)
    if rule.check == "provenance":
        if provenance(source):
            return True, "image source: generated (disclosure required)"
        return False, f"image source: {source}"
    return {"pattern": pattern, "count": count, "length": length}[rule.check](rule, text)
