---
title: Changelog Guide
description: Standards for writing changelog entries in Millennium Dawn.
---

`Changelog.txt` tells players what changed between releases. Skip it entirely for internal work, even when the files are part of the mod.

## When to Add an Entry

- Before merge, the PR author adds one line per distinct player-facing change. On a mixed PR, leave out the internal work.
- Contributor docs, agent instructions, tooling, CI, tests, logging, and refactors that preserve behavior need no entry. If a refactor fixes a bug or improves game performance, describe the result players notice.
- The shared AI entries cover tuning weights, strategies, AI-only gates, and historical or path choices. New or reworked AI systems and new game rules still get an entry.

## Version Sections

Each version section begins with `vX.Y.Z` on its own line. Only add entries under the **top-most version** that has not been tagged/released.

## Category Headings

Use the existing category structure. Common categories:

- Achievements
- AI
- Balance
- Bugfix
- Content
- Database
- Factions
- Game Rules
- Graphics
- Localization
- Map
- Performance
- Quality of Life
- Sound
- Technology
- User Interface

If a change does not fit an existing category, use the closest match. Do not invent new categories without discussing with the project lead.

## Entry Format

```
Category:
 - [TAG] Past-tense verb and what changed for players (Issue #N).
```

**Rules:**

- Category names start at **column 0**.
- Prefix each entry with **one space**, a **hyphen**, and one **space**.
- **`[TAG]` prefix** for country-specific changes; no prefix for global changes.
- **Past tense**: describe what changed, not what will change.
- **Specific**: use the name players see for the focus, event, decision, or mechanic.
- **No em dashes**: use a period to end the sentence.
- **Issue reference**: include `(Issue #N)` when the change resolves or relates to a GitHub issue.

Run `python3 tools/merge_changelog.py --fix` to apply the spacing and ordering rules. Run `python3 tools/merge_changelog.py --preview` to find duplicates and entries worth merging.

## Merge Conflicts

If GitHub reports a conflict in `Changelog.txt`, merge main into your branch on your own machine. Git keeps the entries from both sides. Then run `python3 tools/merge_changelog.py --fix`, commit, and push.

If both sides edited the same entry, you get both versions. Delete the old one.

## Examples

```
Bugfix:
 - [ENG] Fixed the Queen's Family focus branch being impossible to complete (Issue #894).

Content:
 - [HKG] Added a focus tree with 12 branches.
```

## What Makes a Good Entry

1. **Lead with the change**: what was added, fixed, or removed?
2. **Name the specific object**: which focus, event, decision, or mechanic?
3. **Include the impact**: what does the player notice?
4. **Use consistent casing**: match the style of surrounding entries.

## What NOT to Write

- **No padding filler**: "Fixed an issue where the AI would not behave correctly" is not specific enough. Write "Fixed AI sending volunteers to countries it cannot reach."
- **No internal terminology**: players do not know what "immediate block" or "trigger scope" means.
- **No em dashes**: em dashes read as soft connectors and do not fit the changelog style.
- **No future tense**: "Will add" is wrong. "Added" is correct.
- **No duplicates**: if an entry already covers a change, do not add another for the same change.

## Quality Checklist

Before adding an entry, verify:

- [ ] Is it under the correct version section?
- [ ] Does it use the correct category?
- [ ] Is the [TAG] prefix correct (or omitted for global changes)?
- [ ] Is it in past tense?
- [ ] Does it name the affected content and explain what players notice?
- [ ] Does it reference the Issue # if applicable?
- [ ] Does it contain no em dashes?
- [ ] Is it not a duplicate of an existing entry?

## Related Documentation

- [Code Stylization Guide](/dev-resources/code-stylization-guide/), coding standards
- [New General Guidelines](/dev-resources/new-general-guidelines/), event conventions
