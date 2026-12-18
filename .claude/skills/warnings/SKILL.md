---
name: warnings
description: Show all findings from one content validator, optionally filtered by category, severity or staging.
disable-model-invocation: true
---

# List validator findings

Arguments: $ARGUMENTS (`<validator> [category] [errors|warnings] [staged]`).
Use the JSON report, not capped console output. For a summary use [validate](../validate/SKILL.md).

## Select and run

1. Match an actual `validate_*.py` directly under `tools/validation/`. Accept the
   filename or short name and map hyphens to underscores. If unknown, show available
   names and stop. If missing, ask which validator or whether to use the suite.
2. Check supported flags. Append `--staged` only when requested. Stop if the check
   cannot honor it. For `gfx-references` categories `unused-sprite` and
   `unused-sprite-case`, require a full run with `--report-unused`. Staged mode
   skips both. Filter the sidecar rather than suppressing warnings.
3. Run **one** command with a fresh output path. Allow at least ten minutes.
   The suite uses `discover_validators()` and excludes manual-only checks.

```text
python3 tools/validation/validate_<name>.py --path . --no-color -o <scratch>/warnings-<name>.txt
python3 tools/validation/run_all_validators.py --path . --no-color --format json -o <scratch>/warnings-all.json
```

Use the `.json` beside the single validator's `.txt`, or the suite's combined
JSON. Report missing or failed checks. Never call a partial report complete.

## Report

Use the single validator's array or the suite's `issues` array. Filter exactly
by `category` and `severity` (`error` or `warning`) when supplied. Keep source
order. Page the JSON as needed. Do not sample, rewrite or omit results.

- Lead with branch, validator, filters, staged status and total from this run.
- Without a category, first list totals, errors and warnings by category, largest
  total first. Then give the full numbered list in a code block. For a category
  request, omit the index.
- Format: `1. [E] file:line - message` or `[W]`. Omit missing location fields.
  Preserve validator names when present. Never end with “and N more”.
- Warn that reference scans can miss GUI and interpolated IDs. Verify hits before
  deleting anything. Counts reflect the worktree at the time of the run.
