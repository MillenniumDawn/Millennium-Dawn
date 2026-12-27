---
name: fix-issue
description: Pick up and fix an actionable GitHub issue or quoted task, then open or update its PR.
---

# Fix one issue

Request: $ARGUMENTS.

1. Use the quoted task directly. For a number, read `gh issue view <number> --json title,body,labels,comments`.
   With neither, compare `gh issue list --state open --limit 40` with open PRs
   and pick one uncovered issue. Check for an existing fix before claiming it.
2. Require a clear reproduction or a specific task with a sibling implementation.
   Stop and explain if the request is vague, large, crosses many systems or countries,
   needs new art, audio or map assets, or leaves design or balance open. Never
   substitute unrelated work if nothing qualifies.
3. Reuse the task branch for an existing PR. Otherwise fetch `origin` and branch
   from `origin/main` per `AGENTS.md` before editing. Protect unrelated work;
   use a separate worktree if needed.
4. Trace the cause or verify the sibling pattern. Only then claim a real issue
   with `gh issue edit <number> --add-assignee @me`. Make the smallest fix,
   including required English keys. Check the diff and run the applicable checks.
5. Stage only this work. Commit with `Closes #N` in the body for a real issue.
   Follow [open-pr](../open-pr/SKILL.md), passing the number unless the task was
   quoted. Report the fix, checks and PR result.
