# SPEC — content-gate

Deterministic content-compliance gate for generated copy. One command (or one
Python call) runs a JSON rule file over a text (and optional image provenance)
and returns a structured report: warnings, blocks, reading level, photo
provenance. **Warn-only by default — the gate advises, it never silently
kills content.**

## HARD CONSTRAINTS (violation = rejected work)

1. **Never read, import or copy anything from any client or company
   repository.** Nothing in this repo may contain client
   names, client data, industry-specific rule content, or company tooling.
   This is a fresh implementation from this spec only.
2. **No network, ever.** No imports of `urllib`, `requests`, `http`, sockets,
   or subprocess calls to remote services in the package or tests. Tests run
   fully offline.
3. **No third-party runtime dependencies.** Python 3.9+ standard library only.
   No `pip install` for the core. (Dev tooling is not vendored.)
4. **Deterministic.** `Gate.run()` must not call `time`, `datetime`, `random`,
   `os.environ` (except zeroing nothing) or any nondeterministic source. Same
   input ⇒ byte-identical `json.dumps(report, sort_keys=True)` output.
5. Test runner: **stdlib `unittest`** — `python3 -W ignore::ResourceWarning -m unittest discover -p "test_*.py"` from the repo root. Do NOT install or use pytest.
6. Python style: 4-space indent, no wildcard imports, type hints on public
   functions, docstrings on every public function (Google style, one line minimum).

## FILE LAYOUT (exact; create exactly these, nothing else)

```
content-gate/
  SPEC.md                 (already present — do not modify)
  pyproject.toml          (already present — do not modify)
  LICENSE                 (already present — do not modify)
  README.md               (stub present; another party owns it — DO NOT EDIT)
  .gitignore              (already present — do not modify)
  .github/workflows/ci.yml (already present — do not modify)
  contentgate/
    __init__.py           (exports Gate, gate_text, RulesError; __version__ = "1.0.0")
    rules.py              (Rule, RuleSet, load_rules, RulesError)
    reading.py            (flesch_kincaid_grade, count_syllables)
    checks.py             (pattern/count/length/provenance/reading-level check fns)
    gate.py               (Gate, Report assembly)
    cli.py                (main() — console entry point)
  rules/
    default.json          (shipped default rule set — see schema below)
  tests/                  (owned by ANOTHER agent — do not create or edit)
  examples/               (owned by another party — do not create)
```

## PUBLIC API (frozen signatures)

```python
from contentgate import Gate, gate_text, RulesError

# One-liner: rules file + text -> report dict
report = gate_text("Buy now! Book a free demo today.", rules_path="rules/default.json")

# Object form (reusable gate)
g = Gate.from_file("rules/default.json")
report = g.run(text, image_source=None)   # image_source: str | None

# Report shape (exact keys — see below)
```

`gate_text(text: str, rules_path: str, image_source: str | None = None) -> dict`

## RULE JSON SCHEMA (frozen)

```json
{
  "version": 1,
  "defaults": {"severity": "warn"},
  "rules": [
    {
      "id": "kebab-case-id",
      "name": "Human readable name",
      "description": "What this rule guards",
      "check": "pattern | count | reading_level | length | provenance",
      "severity": "warn | block",
      "enabled": true,
      "message": "Optional fixed message; default built from the match"
    }
  ]
}
```

Check-specific parameters (only the relevant ones present per rule):

| check          | params                                             |
|----------------|----------------------------------------------------|
| `pattern`      | `patterns: [regex, ...]` (≥1), `case_insensitive: true` (default), `word_boundaries: false` (default) |
| `count`        | `patterns: [...]` — **each pattern entry is one family**; `max_count: int ≥ 1`; hit when **distinct families with ≥1 match > max_count** |
| `reading_level`| `max_grade: int` (default 12); hit when grade > max_grade |
| `length`       | `min_chars: int` (optional), `max_chars: int` (optional); hit when text len outside the given bounds (a bound absent = unbounded on that side) |
| `provenance`   | hit when `image_source == "generated"` (disclosure flag); no other params |

Validation rules (raise `RulesError` with a message naming the offending id or
index; the CLI maps this to exit code 2):

- top level: `version` must be `1`; `rules` must be a non-empty list;
  `defaults.severity` must be `warn` or `block`
- each rule: `id` unique across file, regex `^[a-z0-9][a-z0-9-]*$`, length ≤ 64;
  `name` non-empty string (whitespace-only rejected); `check` one of the five kinds; `severity`
  `warn`/`block`; `enabled` boolean (default `true`); `message` string if present
- `pattern`/`count`: `patterns` non-empty list of strings; every pattern must
  compile with `re.compile` (case-insensitive flag as applicable) — invalid
  regex = `RulesError`
- `count`: `max_count` int ≥ 1
- `length`: at least one of `min_chars`/`max_chars` present; both ints ≥ 0;
  `min_chars` (if both present) ≤ `max_chars`
- `reading_level`: `max_grade` int ≥ 0

`load_rules(path) -> RuleSet`; `RuleSet` holds `.rules` (list of `Rule` with
`.id .name .description .check .severity .enabled .message .params`) and
`.defaults`; `RuleSet.to_dict()` round-trips losslessly.

## READING LEVEL (frozen algorithm — implement EXACTLY)

```
syllables(word):
    w = word.lower(), keep only a-z (strip everything else)
    if w empty: 0
    n = number of maximal runs of [aeiouy]+ in w          (regex [aeiouy]+)
    if w ends with "e" AND not with "ee" AND not with "le" AND n > 1: n -= 1
    return max(1, n)

words(text):  whitespace-split tokens containing at least one letter
sentences:    count of [.!?]+ runs; if zero, 1
              (a "word" also requires the token to contain a letter;
               sentence count counts tokens after splitting that contain a letter,
               minimum 1)
fk = 0.39 * (words/sentences) + 1.015 * (syllables/words) - 15.59
flesch_kincaid_grade(text) -> float | None   (None iff no words)
```

**FROZEN test values (assertAlmostEqual, 3 decimals — do not recompute, do not "fix"):**

| fixture                                                                  | expected grade |
|--------------------------------------------------------------------------|----------------|
| `The cat sat on the mat.`                                                | `-12.235`      |
| `The quick brown fox jumps over the lazy dog.`                           | `-10.839444`   |
| `The committee deliberately reviewed the documentation and recommended significant modifications to the process. They also asked for a simpler plan.` | `-9.30475` |
| `This post contains no punctuation words`                                | `-11.7275`     |
| `` (empty/whitespace-only)                                              | `None`         |

Reading-level check: warn when `grade is not None and grade > max_grade`.
(Grade below 0 is legal — never clamp.)

## GATE BEHAVIOR (frozen semantics)

- `Gate.run(text, image_source=None)` runs every **enabled** rule, in file
  order; disabled rules appear in `checks` with `"enabled": false` and are
  never evaluated **at run time** (no hit). Load-time validation is
  unconditional — a disabled rule with invalid params still fails at load
  (fail-fast), by design.
- `severity: "warn"` hits land in `warnings[]` and do NOT affect `ok`.
  `severity: "block"` hits land in `blocks[]` and make `ok` false.
- Report dict — **exact keys**:

```python
{
  "ok": bool,                # True iff zero active block hits
  "warnings": [ {rule-entry} ],   # file order
  "blocks":   [ {rule-entry} ],   # file order
  "checks": { rule_id: {"enabled": bool, "hit": bool, "severity": str, "detail": str} },
  "reading_level": {"grade": float|None, "max_grade": int|None, "hit": bool},
                    # reflects the FIRST reading_level rule in file order
                    # (max_grade None when no such rule); if several, all
                    # still evaluated as normal rules, this key shows first
  "provenance": {"ai_images": bool|None, "source": str|None},
                    # source "generated" -> ai_images True;
                    # "catalogue","library","client_media","none" -> False;
                    # None/absent -> ai_images None (unknown = never a false negative)
  "summary": {"rules_total": int, "rules_active": int,
              "warnings": int, "blocks": int}
}
```

  Each rule-entry: `{"id": str, "name": str, "severity": str,
  "message": str, "detail": str}` where `detail` carries the evidence
  (matched snippet / count / grade / length / source value).
- `provenance` key always present (computed from `image_source` regardless of
  whether a provenance rule exists).
- `message` default when rule has none:
  - pattern: `matched: "<first matched substring>"`
  - count: `"<n> distinct CTA families (max <max_count>)"`
  - length: `length <n> (min <m>/max <M>)` (absent bounds omitted)
  - reading_level: `grade <g> exceeds max <max_grade>`
  - provenance: `image source: generated (disclosure required)`

## CLI (frozen)

`contentgate check <text-file> [--rules <file.json>] [--image-source <value>] [--json]`

- `--rules` default: `rules/default.json` resolved relative to CWD; missing
  file or invalid rules → exit **2** with a one-line error on stderr.
- `--image-source` default: absent → `None`.
- default output: one line per finding on stdout
  (`WARN <id>: <message>` / `BLOCK <id>: <message>`), then a summary line
  `GATE OK` or `GATE BLOCKED (<n> blocks, <m> warnings)`, then
  `reading level: <grade> (max 12)` / `image source: <source> (ai_images: yes|no|unknown)`.
- `--json`: single JSON object on stdout (the report, `indent=2`, keys sorted
  — must equal `json.dumps(gate_text(...), sort_keys=True, indent=2)`).
- Exit codes: **0** = ok (warnings allowed); **1** = blocked; **2** = usage or
  rules error. Unknown flag or missing text file → 2.
- Text file read as UTF-8; decode error → 2.

## DEFAULT RULE FILE (rules/default.json — write exactly this content)

```json
{
  "version": 1,
  "defaults": {"severity": "warn"},
  "rules": [
    {"id": "reading-level", "name": "Reading level", "description": "Copy must stay at or below the configured grade level (default 12).", "check": "reading_level", "max_grade": 12, "severity": "warn", "enabled": true},
    {"id": "cta-limit", "name": "One clear call to action", "description": "More than two distinct CTA families dilutes the single action the post should take.", "check": "count", "max_count": 2, "severity": "warn", "enabled": true, "message": "More than one distinct call to action; keep a single clear next step.", "patterns": ["\\b(sign up|register now|book (a |an |your )?(free|no[- ]?cost) (demo|call|consultation))\\b", "\\b(claim (your|the) (free )?(trial|coupon|offer))\\b", "\\b(schedule (a |your )?(demo|call))\\b"]},
    {"id": "banned-superlatives", "name": "Unverified superlatives", "description": "Absolute claims that need substantiation.", "check": "pattern", "severity": "warn", "enabled": true, "message": "Absolute claim found; back it with evidence or soften it.", "patterns": ["\\b(best|guaranteed|100% (safe|effective|guaranteed)|proven (miracle|cure))\\b"]},
    {"id": "post-length", "name": "Post length", "description": "Keep generated posts inside sane bounds.", "check": "length", "min_chars": 40, "max_chars": 5000, "severity": "warn", "enabled": true},
    {"id": "ai-image-disclosure", "name": "AI image disclosure", "description": "Flag AI-generated imagery so it can be disclosed.", "check": "provenance", "severity": "warn", "enabled": true}
  ]
}
```

## TEST ACCEPTANCE (for the test-writing lane — frozen expectations)

Suite: `tests/test_rules.py`, `tests/test_reading.py`, `tests/test_checks.py`,
`tests/test_gate.py`, `tests/test_cli.py` (unittest, offline, synthetic
fixtures only; ≥ 30 test methods total). Mandatory behaviors:

- `test_rules`: valid file loads; missing `id` → RulesError; duplicate id →
  RulesError; invalid regex → RulesError; unknown `check` kind → RulesError;
  `count` with `max_count: 0` → RulesError; `length` with no bounds →
  RulesError; `min_chars > max_chars` → RulesError; default severity from
  `defaults` applied; `enabled` default `true`; `to_dict` round-trip.
- `test_reading`: the five FROZEN values above (assertAlmostEqual 3 decimals);
  grade is never negative-clamped (assert the negative values as-is);
  `flesch_kincaid_grade("   ") is None`; unicode text does not raise.
- `test_checks`: pattern hit and clean-miss; `case_insensitive` default true
  (uppercase input still matches); `word_boundaries: true` requires `\b`
  behavior ("cats" must NOT match pattern `cat\b`... i.e. pattern `\bcat\b`
  matches "the cat" but not "catalog"); count: exactly `max_count` families →
  no hit; `max_count + 1` families → hit; two different patterns matching the
  same family counted once per family (family = pattern index); length min/max
  inclusive bounds (len == min_chars is legal); provenance mapping
  generated→True / catalogue,library,client_media,none→False / absent→None.
- `test_gate`: warn hits never flip `ok`; block hit flips `ok` false; disabled
  rule not evaluated (its `checks` entry `"enabled": false`, `"hit": false`);
  `provenance` present with `source: None` when no `image_source`;
  determinism: two runs on the same input produce identical
  `json.dumps(report, sort_keys=True)`; `summary` counts consistent;
  report contains exactly the frozen keys (no extras, none missing).
- `test_cli`: run `python3 -m contentgate` via `subprocess` against fixture
  files written to `tempfile.mkdtemp()` — ok exit 0; blocked fixture exit 1;
  missing rules file exit 2; `--json` output parses and matches the gate
  `run` report; `--image-source generated` reflected in `provenance`.

`python3 -m contentgate` must work: `__main__.py` in the package calling
`cli.main()`.

## DONE MEANS (all must be true; write nothing to this file)

1. `python3 -W ignore::ResourceWarning -m unittest discover -p "test_*.py"`
   from repo root: **all tests pass, 0 failures, 0 errors**.
2. `python3 -m contentgate check examples/post_good.json.txt` style smoke:
   CLI runs, exit codes 0/1/2 behave as frozen, `--json` output is valid JSON.
3. `python3 -c "import contentgate; g = contentgate.Gate.from_file('rules/default.json'); r = g.run('Buy now! Book a free demo today. ' * 5)` imports clean and returns a dict with the frozen keys.
4. No file in the repo contains a network import or a reference to a client
   name (the owner's quarantine word list — client/company terms, kept out
   of this public spec on purpose — must grep zero hits in
   `contentgate/`, `rules/`, `tests/`, `README.md`).
5. `git status` clean except for your own new files (no `__pycache__`, no
   stray `.log`).

## STOP RULES

- A test failing because its module does not exist yet is normal progress —
  keep going.
- Stop (and write `REPORT.md`) only when the SAME step fails TWICE for the
  SAME reason, or when a FROZEN value would have to change to pass. Never
  alter a frozen value to make a check pass — fix the check or stop.
- Run the test suite ONE AT A TIME, never in parallel.
- Write `REPORT.md` at the end: what you built, exact test command output
  (real), and any deviation (there should be none).
