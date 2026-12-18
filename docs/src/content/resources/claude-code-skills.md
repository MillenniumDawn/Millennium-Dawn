---
title: Claude Code Skills
description: AI-assisted development tools built into the Millennium Dawn repository
---

The Millennium Dawn repository includes a set of Claude Code skills, slash commands that automate common development tasks. They are available to anyone using [Claude Code](https://claude.ai/code) with the repository open.

> **Setup**: Claude Code reads `.claude/` automatically when you open the repo. No additional configuration is needed.

---

## Quick Reference

| Skill                         | What it does                                              |
| ----------------------------- | --------------------------------------------------------- |
| `/validate`                   | Run the full suite or use `staged` for staged files       |
| `/standardize <file>`         | Format a file to project conventions                      |
| `/new-focus <TAG>`            | Scaffold a focus tree and English localisation            |
| `/add-leader <TAG>`           | Scaffold generals, field marshals, and admirals           |
| `/lifecycle-check <TAG>`      | Check a branch against the focus tree lifecycle checklist |
| `/search-filter-check <file>` | Check the search filters on every focus                   |
| `/content-review <file>`      | Check content against the review guide                    |
| `/adversarial-review`         | Look for edge cases and silent failures                   |
| `/audit [file]`               | Review a file or the whole branch                         |
| `/fix-issue <number>`         | Fix a GitHub issue and open or update a PR                |
| `/changelog`                  | List player-facing changes and merge duplicate entries    |

---

## How the Review Skills Relate

There are three review skills with different scopes:

**`/adversarial-review`**: looks for cases where a change breaks in practice, such as an event firing in the wrong scope.

**`/content-review`**: focused on design quality. Checks the full developer content review guide: economic balance, political guidelines, visual standards, military counts, AI rules, and miscellaneous checklist items. Best when a developer thinks their content is submission-ready.

**`/audit`**: combines the relevant checks for correctness, edge cases, performance, simplicity, and content. Reviewers report findings. The assistant applies fixes only when asked.

---

## Lifecycle Skills

For developers building new country content, the recommended flow is:

1. `/new-focus <TAG>`: scaffold the focus tree file
2. `/add-leader <TAG>`: scaffold generals and admirals once OOB is drafted
3. `/search-filter-check <file>`: validate search filters before submitting
4. `/lifecycle-check <TAG>`: audit which lifecycle items are done
5. `/content-review`: full design quality pass
6. `/audit`: review the branch
7. `/validate`: run local validation if needed, otherwise leave it to CI
8. `/changelog`: record [player-facing changes](/dev-resources/changelog-guide/) only

---

## Validation and Standardization

**`/validate [staged] [strict]`** runs the Python validation tools in `tools/`. The `staged` flag limits checks to staged files; `strict` fails on any error (useful in CI).

**`/standardize <file>`** runs `tools/standardization/standardize.py` against a specific file and reports what was reformatted. This handles property ordering, logging insertion, and removal of empty blocks automatically.

---

## Under the Hood

Skills are Markdown files in `.claude/skills/<name>/SKILL.md`. Each file contains instructions that Claude Code follows when the skill is invoked. Reference docs used by the skills live in `.claude/docs/`.

Edit `SKILL.md` under `.claude/skills/`, not a separate copy. For clients that read `.agents/skills/`, see the [project skill setup](https://github.com/MillenniumDawn/Millennium-Dawn/blob/main/.claude/skills/README.md).

---

## Related Resources

- [Focus Tree Lifecycle Checklist](/dev-resources/focus-tree-lifecycle-checklist/)
- [Content Review Guide](/dev-resources/content-review-guide/)
- [New General Guidelines](/dev-resources/new-general-guidelines/)
- [Code Stylization Guide](/dev-resources/code-stylization-guide/)
