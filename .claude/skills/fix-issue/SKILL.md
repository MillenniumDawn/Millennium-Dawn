---
name: fix-issue
description: 'Find an actionable open GitHub issue (or take an issue number or quoted task), implement the fix, commit, and open or update a PR. Use when asked to fix an issue or pick up work from the tracker, e.g. "/fix-issue 1354".'
---

Implement one actionable issue and open a pull request. Take only work that is small
and specified well enough to implement from the issue plus repo context, with no design
or balance decision left open.

Arguments: an issue number, a quoted task description, or none to auto-select.
Requested arguments: $ARGUMENTS

## 1. Pick the work

- A quoted task is the work item. Skip the issue search.
- An issue number: `gh issue view <number> --json title,body,labels,comments`.
- Otherwise list open issues and open PRs (`gh issue list --state open --limit 40`,
  `gh pr list --state open`) and pick an issue no open PR covers.

Eligible work is a bug with a clear reproduction, or a concrete task that names the
country, system, or files it touches and has a sibling implementation to mirror.

Skip the issue, and say why, when it is vague, needs a design or balance decision,
needs new art, audio, or map assets, spans many systems or countries, or is a large
feature. When in doubt, report it back.

If the requested issue is not actionable, or no candidate qualifies, report why and stop.
Do not substitute an unrelated fix.

## 2. Select the branch and diagnose

Use the existing task branch when updating a PR. Otherwise, before editing, choose
its name from `AGENTS.md` and branch from the fetched default branch:

```bash
git fetch origin
git switch -c <branch> origin/main
```

Keep unrelated work intact. Use a separate worktree if needed.

Read the issue, then the code it names, and understand the data flow before editing.

- Bug: trace where the wrong value or branch comes from. Confirm the cause in code. Do
  not guess.
- Task: find a sibling implementation and reuse its structure.

Once confirmed, claim the issue with `gh issue edit <number> --add-assignee @me`.
Skip this for a quoted task. Leave unrelated problems alone.

## 3. Implement

Make the smallest change that resolves the issue. Follow `AGENTS.md` and the matching
`.claude/docs/` reference, and add every required loc key. Do not refactor nearby code
or fix unrelated problems in the same commit.

## 4. Verify and commit

Review the diff, follow the checks in `AGENTS.md`, and stage only this work.
Commit with a short description and `Closes #N` in the body for an issue fix.
Omit the issue reference for a quoted task.

## 5. Publish and report

Follow [open-pr](../open-pr/SKILL.md) for the changelog, push, and PR creation or
update. Pass the issue number unless this was a quoted task. Report what changed,
what was verified, and the PR result.
