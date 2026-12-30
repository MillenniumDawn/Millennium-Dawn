---
name: validate
description: Run content validators on explicit request and summarize findings by category.
disable-model-invocation: true
---

# Validate content

Map $ARGUMENTS (`staged`, `strict` or both) to `--staged` and `--strict`.
Run `python3 tools/validation/run_all_validators.py <flags>` from the repo root.
Group errors by validator with `file:line`, description and total. Report failed
or incomplete checks. Say all passed only on a clean run. For the full list from
one validator use [warnings](../warnings/SKILL.md).
