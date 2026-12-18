---
name: content-review
description: Review a file or branch against the country content checklist and flag merge blockers.
---

# Content review

1. Read the requested file ($ARGUMENTS), or `git diff origin/main...HEAD` and
   `git log origin/main..HEAD --oneline` for the branch. Reuse current context.
2. Follow [content checks](../../docs/content-guidelines.md) and the linked team
   checklist for the affected categories only.
3. For an open PR, flag a missing body or a title or body that misstates the
   changes as `[blocker]`. Name the unsupported claim or omission.
4. Report numbered findings by file and type, with category, line, impact and
   correction. Mark merge blockers `[blocker]`. Give counts by category or say
   no content issues were found. State what was not verified.
