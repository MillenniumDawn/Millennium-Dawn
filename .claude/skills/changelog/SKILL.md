---
name: changelog
description: Record player-facing changes, deduplicate Changelog.txt or prepare version, beta and release pages.
---

# Changelog

Request: $ARGUMENTS. Follow `docs/src/content/resources/changelog-guide.md` for
eligibility, wording, grouping and checks.

1. Review `git log origin/main..HEAD --oneline` and `git diff origin/main...HEAD`.
   Reuse the caller's diff if current. Skip internal work and routine AI tuning.
   On mixed PRs list only player-facing outcomes. If none qualify, say why and stop
   before editing or formatting, unless explicitly asked for maintenance below.
2. Read only the current version. Preview before editing. Extend matching entries
   or add one line per distinct change in existing categories. Keep tags and issue
   numbers from the commits. Do not invent a heading or rewrite unrelated entries.
3. Run the guide's checks for edits, including after a merge affecting both sides.
   Resolve findings involving your entries. Report lines added or extended,
   skipped work and remaining warnings.

## Explicit maintenance only

- Cleanup: preview and check the requested entries without adding branch changes.
- Version argument (e.g. `v2.1.0`): ask about publishing the finished version
  **before** inserting the new heading. Release rendering reads only the top version.
- Beta or release page: run `python3 tools/merge_changelog.py --beta` or
  `python3 tools/merge_changelog.py --release "Name"`. Both run `--fix` first.
  Check the generated diff and follow `docs/CONTRIBUTING.md`, including Markdown lint.
