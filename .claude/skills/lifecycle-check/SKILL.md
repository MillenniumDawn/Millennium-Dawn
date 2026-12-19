---
name: lifecycle-check
description: Check a country's focus tree lifecycle for missing work and readiness for review.
---

# Check country progress

TAG: $ARGUMENTS. If absent, infer from `git diff origin/main...HEAD --name-only`.
Ask if ambiguous. Use [the lifecycle checklist](../../../docs/src/content/resources/focus-tree-lifecycle-checklist.md)
for the items and phases, not a fixed list of filenames.

- Resolve trees by country filter per “Files and container” in
  `.claude/docs/focus-tree-reference.md`. Include shared focuses. Compare rewards
  with focus count and inspect stubs.
- Trace actual idea, decision, event, AI strategy and game rule IDs. Follow
  history to active OOBs, characters and name lists. Check roles against forces.
- Resolve English keys across files, including shared files. Check party hooks,
  scripted text, icons and portrait paths. A directory or placeholder is not proof.
- Require [changelog](../changelog/SKILL.md) coverage only for qualifying changes.
  Check first contributions against `docs/src/content/misc/authors.md`.
- Require evidence for approvals, testing, error logs and handoffs. Draft approval
  precedes coding. Do not infer manual steps from files.

Lead with missing trees, OOBs or English text. Group applicable items by phase,
one path or reason per line. Use `[✓]` done, `[✗]` missing, `[~]` partial or `[?]`
manual confirmation needed. Total each status.
