---
name: close-issue
description: Close a GitHub issue with a brief fix summary on explicit request.
disable-model-invocation: true
---

# Close an issue

Arguments: $ARGUMENTS (`<number> [summary]`). Require the issue number.

1. Use the supplied summary. Otherwise read `gh issue view <number> --json title,body`,
   `git log origin/main..HEAD --oneline` and the relevant `git diff origin/main...HEAD`.
   Explain the verified cause and fix in one to three sentences. Stop if unclear.
2. Run `gh issue close <number> --comment "<summary>"`. Report the URL and outcome.
