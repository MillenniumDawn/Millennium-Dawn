---
title: Changelog Guide
description: What belongs in Millennium Dawn's changelog and how to combine related entries.
---

`Changelog.txt` tells players what changed between releases. If nothing changed for
players, leave the file alone. That includes sorting or formatting it.

## When to Add an Entry

Before merge, the PR author lists each distinct player-facing change. Judge by
impact, not which files changed.

- **Internal only:** Skip contributor docs, agent instructions, tooling, CI, tests,
  logging and behavior-preserving refactors, even in game files.
- **Mixed PR:** Describe the fix or improvement players notice. Leave out the
  implementation. For instance, list the decision that now pays out, not the new
  logging or tests.
- **AI:** Shared AI entries cover weights, strategies, AI-only gates and path or
  historical choices. List new or reworked AI systems, player-facing rules,
  mechanics, content and other fixes separately.

## Entry Format

Use the top unreleased `vX.Y.Z` section and the closest existing category. Keep
category headings at column zero. Start each entry with one space, a hyphen and a
space. End with a period.

```text
Content:
 - [BOL] Added events for Hugo Banzer's illness, Jorge Quiroga's succession, and Banzer's death (Issue #2113).

Bugfix:
 - [IRQ] Fixed two Kurdish event outcomes moving stability by 100% instead of 1% (Issue #6179).
```

- Start with a past-tense verb. Name the focus, event, decision or mechanic as
  players see it. Avoid script IDs, technical causes, filler and em dashes.
- Aim for fewer than 120 characters before the issue reference. CI rejects new
  lines over 200 characters including tags and the issue reference.
- Prefix country changes with `[TAG]`. Omit the prefix for global changes. Include
  related issue numbers as `(Issue #12, #34)`.
- Extend an existing entry instead of repeating it. For one fix in two countries,
  use `[ERI]/[ETH]`. For many countries, list them in the sentence. Keep separate
  fixes on separate lines even when they share a PR.

## Check Your Changes

Run from the repository root. Preview before editing to find entries to extend.

```bash
python3 tools/merge_changelog.py --preview
python3 tools/merge_changelog.py --fix
python3 tools/merge_changelog.py --preview
python3 tools/linting/check_changelog.py
```

`--fix` sorts and formats the current version and removes exact repeats within a
category. Check the diff. Merge suggestions only when they describe the same
change. Keep every affected tag and issue number. Resolve cross-category repeats
in the best category and leave unrelated entries alone.

During a changelog cleanup, replace a pile of small related entries with one summary
line, such as one line for a country's fixes. Keep only its main issue numbers.

## Merge Conflicts

If both branches changed `Changelog.txt`, check the merged file for both versions
of an edited line. Keep the current wording and all relevant tags and issues, then
repeat the checks. See [changelog tools](https://github.com/MillenniumDawn/Millennium-Dawn/blob/main/tools/README.md#clean-up-the-changelog)
for merge and release commands.

## Related Documentation

- [Git Workflow](/dev-resources/git-workflow/#pull-requests)
- [Code Stylization Guide](/dev-resources/code-stylization-guide/#events), event conventions
