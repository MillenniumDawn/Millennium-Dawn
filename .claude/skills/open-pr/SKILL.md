---
name: open-pr
description: Create or update a PR with a BLUF body, linked issues, and the applicable changelog entries.
user-invocable: true
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
  - Glob
  - Grep
---

Create a draft PR for the current branch, or update its existing open PR.

Arguments (optional, space-separated): issue numbers to close (`1354 1261`) and a quoted
title override (`"Fix Cuba AI and Egypt bugs"`).

Requested arguments: $ARGUMENTS

## Steps

### 1. Read the branch

```
git rev-parse --abbrev-ref HEAD
git log origin/main..HEAD --oneline
git diff origin/main...HEAD --stat
git diff origin/main...HEAD
```

With no commits ahead of `main`, stop: "No commits ahead of main, nothing to open a PR
for."

### 2. Issues

Bare integers in `$ARGUMENTS` are issues to close. For each, run
`gh issue view <N> --repo MillenniumDawn/Millennium-Dawn --json number,title,body,labels`
and use it to describe the change accurately. Skip a number `gh` cannot read and say so.

With no issue numbers, collect `#N` references from the commit messages as candidates.
Do not add `Closes` lines for them. Report them at the end.

### 3. Title

Use the quoted title verbatim. Otherwise use the most descriptive commit subject, under
70 characters, and append `(#N, #M)` when issues were given.

### 4. Body

BLUF format, as `AGENTS.md` requires:

```
## Bottom line

One or two sentences: what changes and who it affects.

## How

- Only for details that are not obvious from the bottom line.

Closes #N

This is an AI-generated PR. Please review accordingly.

BLUF
```

- Start with `## Bottom line` and end with `BLUF` on its own line.
- Lead with the outcome for players or, for internal work, contributors. No
  root-cause narration, file paths, or commit hashes in the bottom line.
- Add `## Why` only when the reason is not obvious. Add `## How` only for non-obvious
  details, as plain one-line bullets. Omit empty sections.
- Say what was checked and what was not, such as "Not tested in game."
- Keep `This is an AI-generated PR. Please review accordingly.` exactly as written,
  above `BLUF`, as `AGENTS.md` requires.
- One `Closes #N` per line, above `BLUF`. When different bullets close different
  issues, append `Closes #N` to the bullet it belongs to.
- No test plan in the body. `/test-plan` adds one when asked.
- Never use em dashes in the title, body, or changelog.

### 5. Changelog

Skip internal-only PRs. Apply [the changelog rules](../changelog/SKILL.md) to the
player-facing changes. Only if entries need adding or extending, commit
`Changelog.txt` separately as `Update Changelog.txt`.

### 6. Push and publish

```
git push -u origin HEAD
gh pr list --head <branch> --state open --json number,title,body,url
```

Write the body to a scratch file. If the lookup fails or is ambiguous, stop.

- No open PR: `gh pr create --draft --repo MillenniumDawn/Millennium-Dawn --title "<title>" --body-file <file>`.
- Existing PR: preserve its issue links, test plan, and reviewer notes. Use
  `gh pr edit <number> --body-file <file>` and update the title if needed. Do not
  create a second PR or change draft status.

### 7. Report

1. The PR URL.
2. Changelog entries added or extended, or why none were needed.
3. Any `#N` candidates found in commits, with: "To link these issues, re-run as
   `/open-pr N M`."
