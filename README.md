<p><img src="./assets/banner.svg" width="100%" alt="content-gate: a deterministic, offline content-compliance gate for generated copy."></p>

# content-gate

[![CI](https://github.com/daniellijames/content-gate/actions/workflows/ci.yml/badge.svg)](https://github.com/daniellijames/content-gate/actions/workflows/ci.yml) ![84 offline tests](https://img.shields.io/badge/tests-84%20offline-121110) ![stdlib only](https://img.shields.io/badge/dependencies-none-121110) [![MIT](https://img.shields.io/badge/license-MIT-121110)](LICENSE) [![Portfolio](https://img.shields.io/badge/portfolio-daniellijames.vercel.app-e5431d)](https://daniellijames.vercel.app/)

A deterministic content-compliance gate for generated copy. Point it at a
text (and optionally the provenance of an image) and it runs a JSON rule
file over the content, returning a structured report: warnings, blocks,
reading level, and photo provenance.

**Warn-only by default: the gate advises, it never silently kills
content.** A rule's `severity` decides whether a hit is a warning (reported,
`ok` stays true) or a block (reported, `ok` flips false). You decide what
blocks; the gate just tells you.

## Why

Generated copy (social posts, product text, support replies) ships with
compliance risk that only a human reviewer catches, if they catch it at
all: absolute claims that need evidence, ten calls to action in one post,
copy written at a college reading level for a general audience, or an
AI-generated photo passed off as a real one. `content-gate` is the
deterministic first pass: the same input always produces the same report,
the whole thing runs offline, and the result is a JSON object a pipeline
(or a person) can act on. It is the gate I run in front of human review on
a client social-content pipeline; this repo is that design, written fresh
and generalized, with no client data, no client dependencies.

## What it checks

Five check kinds, configured purely in JSON:

| check         | what it does                                                        |
|---------------|---------------------------------------------------------------------|
| `pattern`     | regexes that must (or must not, via your rules) appear in the text  |
| `count`       | caps distinct pattern *families* per post (e.g. "at most 2 CTAs")    |
| `reading_level` | Flesch–Kincaid grade; warns above a cap (default: 12th grade)     |
| `length`      | min/max character bounds                                            |
| `provenance`  | flags AI-generated imagery so it can be disclosed                   |

Shipped rules (`rules/default.json`): reading level ≤ 12, at most two
distinct CTA families, no unverified superlatives, post length 40–5000
chars, AI-image disclosure flag.

## Results

- **84-test offline suite, all passing**: rule validation, the reading-level
  algorithm (frozen fixture values, 3-decimal exact), all five checks, gate
  semantics (warn-only, disabled rules, provenance mapping), determinism
  (byte-identical JSON across runs), and the CLI (exit codes 0/1/2,
  `--json` parity).
- **Deterministic by construction**: no network, no time, no randomness.
  `json.dumps(report, sort_keys=True)` is byte-stable for a given input.
- **Zero runtime dependencies**: Python 3.9+ standard library only (CI runs
  3.11–3.13, the versions on GitHub's current runners; the 3.9/3.10 floor
  holds because the code uses no 3.10+ syntax).

## How to run it

```bash
# one-liner
python3 -c "from contentgate import gate_text; print(gate_text('Buy now! Book a free demo today. ' * 3, 'rules/default.json'))"

# or the CLI
python3 -m contentgate check your_post.txt --rules rules/default.json
python3 -m contentgate check your_post.txt --image-source generated --json
```

Exit codes: `0` = ok (warnings allowed), `1` = blocked, `2` = usage or rules
error.

```python
from contentgate import Gate

gate = Gate.from_file("rules/default.json")
report = gate.run("Buy now! Book a free demo today.", image_source="generated")
# report["ok"], report["warnings"], report["blocks"],
# report["reading_level"]["grade"], report["provenance"]["ai_images"]
```

Add a rule = add a JSON object (see `SPEC.md` for the full schema).
Run the suite: `python3 -W ignore::ResourceWarning -m unittest discover -p "test_*.py"`.

## Provenance semantics

`image_source`: `"generated"` → `ai_images: true` (disclose it);
`"catalogue" / "library" / "client_media" / "none"` → `false`;
absent → `null` (unknown; an unknown is never reported as "no AI images").

## License

MIT. See [LICENSE](LICENSE).
