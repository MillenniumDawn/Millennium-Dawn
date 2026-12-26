---
title: Focus Tree Lifecycle Checklist
page_id: focus-tree-lifecycle-checklist
description: Step-by-step checklist for focus tree development lifecycle
---

**Warning: Reloading this page will reset all checkboxes**

### Drafting Phase

<input type="checkbox"> Lay out the tree in a diagram and plan each focus reward.

- Example: [MD Spain Content](https://drive.google.com/file/d/1TRd4JlJOCefTLHUeeuZ2jR4ZIQP3s2CT/view)

<input type="checkbox"> Add detailed notes if useful (optional).

- Example: [MD Malta Content](https://docs.google.com/document/d/1fJkTQ5reL2Ie7ZmvlKSR7gusdK4ZPy1DepZiBVaMTzs/edit#heading=h.ygnfuf8mihof)

<input type="checkbox"> Draft is approved by mentor/lead developer

**DO NOT PROCEED UNTIL THIS STEP IS COMPLETED**

### Coding Phase

<input type="checkbox"> Focus tree layout is transferred to hoi4

- This can be either via [Croc's Focus Tree Tool](/dev-resources/focus-tree-tool/) or via manually scripting it

<input type="checkbox"> Focus tree completion rewards are set (create stubs if decisions/ideas are mentioned)

<input type="checkbox"> National Ideas are created

<input type="checkbox"> National Decisions are created

<input type="checkbox"> Any specific mechanics are created (can be part of previous points)

<input type="checkbox"> History file for the country is updated

<input type="checkbox"> OOB for country is updated

<input type="checkbox"> Check [commanders and advisors](/dev-resources/new-general-guidelines/) against the starting OOB

<input type="checkbox"> Check [political party localisation and hooks](/dev-resources/scripted-effects-reference/#adding-subideology-parties) in the politics view

<input type="checkbox"> Localisation for Focus tree is done

<input type="checkbox"> Localisation for Ideas is done

<input type="checkbox"> Localisation for decisions is done

<input type="checkbox"> Unit Namelists are Created

<input type="checkbox"> Influence/Investment AI is created

<input type="checkbox"> Game rules for allowing player customization

<input type="checkbox"> Any scripted localisation or other tooltips/scripts done

#### Graphics Phase

This section is a subsection of coding. It is not imperative to do this if it is not relevant. Do not over request Graphics as they simply will not be done. Please refer to graphics-sound for this section.

<input type="checkbox"> GFX is created for focuses (custom icons can be requested or made by yourself, ~15% of custom icons is considered normal and enough)

<input type="checkbox"> GFX are created for ideas

<input type="checkbox"> GFX is created for leaders, techs, etc.

#### Polish Phase

Check the content in a fresh campaign before handing it to testers.

<input type="checkbox"> Spell check your tree and localization

<input type="checkbox"> Ensure the error.log is completely clear of anything relevant to your content

<input type="checkbox"> Complete at least one singular playtest before presenting it to the playtesters

<input type="checkbox"> Run a performance check on your content

<input type="checkbox"> Draft is reported as done to lead dev and confirmed to be ready for testing

<input type="checkbox"> Verify all effects match up with the standards in [MD Code Resource](/dev-resources/code-resource/)

### Playtest Phase

<input type="checkbox"> Tester task is written and provided to the playtesters

<input type="checkbox"> Once you have received results implement fixes/improvements to be made

### Completion Phase

<input type="checkbox"> Only player-facing changes are listed in [the changelog](/dev-resources/changelog-guide/)

<input type="checkbox"> First-time contributors are listed in [Authors](/misc/authors/)

<input type="checkbox"> Merge request is created, comments are fixed

<input type="checkbox"> Other localisation teams are notified about incoming content

<input type="checkbox"> Request is merged, job is done, git branch deleted and discord channel archived

---

## Developer Tools

The following Claude Code skills automate checklist items. See [Claude Code Skills](/dev-resources/claude-code-skills/) for the full reference.

| Skill                         | What it automates                                     |
| ----------------------------- | ----------------------------------------------------- |
| `/new-focus <TAG>`            | Scaffolds the focus tree file with required structure |
| `/add-leader <TAG>`           | Scaffolds generals and admirals using count formulas  |
| `/lifecycle-check <TAG>`      | Checks which lifecycle items are done or missing      |
| `/search-filter-check <file>` | Validates search filters on all focuses               |
| `/content-review`             | Runs the full content review checklist                |
| `/validate`                   | Runs all automated validation tools                   |
| `/changelog`                  | Lists player-facing changes in Changelog.txt          |

---

## Modernizing a Stale Tree

This checklist covers drafting and building **new** focus tree content. Bringing an existing tree up to current standards is a different workflow, see the [Focus Tree Modernization Guide](/dev-resources/focus-tree-modernization-guide/) for the audit, per-nation design, and chunked-rewrite method.
