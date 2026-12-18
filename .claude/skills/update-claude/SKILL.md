---
name: update-claude
description: On explicit request, propose reusable project guidance from this session. Confirm before editing.
disable-model-invocation: true
---

# Update project guidance

Summarize the session's changes, decisions and recurring mistakes. Check relevant
instructions and links against current code. Propose only verified lessons that
prevent repeat mistakes and are not obvious from the code.

Search for an existing home first. Extend it and point to it rather than copying:

- `AGENTS.md`: short, frequent guardrails and reading pointers. `CLAUDE.md` imports it.
- `docs/src/content/resources/`: contributor procedures and worked examples.
  Player help goes in `pages/` or `tutorials/` under `docs/src/content/`.
- `.claude/docs/`: agent-specific traps and references. Index additions in
  `.claude/docs/documentation-references.md`. Tool details go in `tools/README.md`.
- `.claude/rules/`: file-specific triggers with `paths:`. Keep unscoped rules brief.
- `.claude/skills/`: task steps. Match `name` to the directory and keep the
  advertised description short and specific. Do not maintain client copies.
- Issues or commits: backlogs, counts and history. Memory: durable project context.

Lead with the recommendation. Give each proposed destination, change and reason.
Ask which to apply. Apply only approved changes, including memory. Update affected
pointers and run `python3 .claude/check_skills.py` for skill or reference changes.
