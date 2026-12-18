---
name: new-focus
description: 'Scaffold a new country focus tree file with a correctly structured root focus and localisation stubs. Use when asked to create, start, or scaffold a focus tree for a country, e.g. "/new-focus SER". Takes the 3-letter TAG.'
---

Scaffold a new focus tree file for a country in Millennium Dawn.

Country TAG (3-letter code): $ARGUMENTS

Steps:

1. Verify the TAG in `common/country_tags/`. If $ARGUMENTS is empty, ask for the TAG.

2. Check for an existing tree using “Files and container” in `.claude/docs/focus-tree-reference.md`. If a tree matches, the destination exists, or ownership is unclear, report the paths and stop before writing.

3. Create `common/national_focus/05_<country_name>.txt` with:
   - A `focus_tree` container block with the correct `id`, `country` filter, and a placeholder `continuous_focus_position`
   - One starter focus block following the required property order (see "Property order" in `.claude/docs/focus-tree-reference.md`)
   - The root focus id following the pattern `TAG_start`
   - All tags capitalised in script IDs (e.g. `SER_free_market_capitalism`, not `ser_free_market_capitalism`)
   - `relative_position_id` on all focuses after the root (all focus trees must use relative positioning)
   - Log `[Root.GetTag]` in a real reward. Omit a log-only reward.
   - `search_filters` (required on all focuses)
   - `ai_will_do` (required on all focuses)
   - Omit defaults, empty blocks, and commented-out placeholders.

4. Create the minimum localisation entry. If `localisation/english/MD_focus_<TAG>_l_english.yml` exists, append to it; otherwise create it with the `l_english:` header. Add keys for `TAG_start` and `TAG_start_desc`. Follow localisation rules: UTF-8 with BOM, 1-space indent, no trailing version numbers.

5. Remind the user of next steps:

   **Immediate setup:**
   - Add `shared_focus` lines if the country should use shared trees (EU, AU, etc.)
   - Set a real icon instead of the placeholder
   - Fill in `continuous_focus_position` after building out the tree

   Then follow the **Focus Tree Lifecycle Checklist** (docs/src/content/resources/focus-tree-lifecycle-checklist.md) and **Content Review Guide** (docs/src/content/resources/content-review-guide.md) for ideas, decisions, history, OOB, leaders, namelists, events, and merge standards.
