---
name: open-pr
description: Create a draft PR or update an open PR, including issue links and player-facing changelog entries.
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
  - Glob
  - Grep
---

# Publish a PR

Arguments: $ARGUMENTS (optional issue numbers and quoted title).

1. Identify the branch. Review `git log origin/main..HEAD --oneline` and
   `git diff origin/main...HEAD`. Stop on `main` or no commits ahead.
2. Verify each supplied issue with `gh issue view <N> --json number,title,body,labels`.
   Report and skip unreadable numbers. Without issue numbers, report commit
   references as candidates for `/open-pr N M`, not issues to close.
3. Skip `Changelog.txt` for internal work. For player-facing changes follow
   [changelog](../changelog/SKILL.md). Commit any new or extended entries
   separately as `Update Changelog.txt`.
4. Run `git push -u origin HEAD`, then
   `gh pr list --head <branch> --state open --json number,title,body,url,headRepositoryOwner`.
   Stop on failure or ambiguity. Check the source repository before editing.
5. Use the quoted title verbatim or a descriptive commit subject under 70 characters
   plus `(#N, #M)` for verified issues. Write the body to a scratch file per
   `AGENTS.md`: outcome and audience first, no paths or hashes in the opening.
   Include checks and limits. Add Why or How only for non-obvious details.
   Put each `Closes #N` on its own line before the required AI disclosure and
   final `BLUF`. Add a test plan only if requested.
6. Publish once and report the URL, changelog result and skipped issues:
   - New: `gh pr create --draft --repo MillenniumDawn/Millennium-Dawn --title "<title>" --body-file <file>`.
   - Existing: preserve links, test plan, reviewer notes and draft status.
     Use `gh pr edit <number> --body-file <file>` and change the title only if needed.
