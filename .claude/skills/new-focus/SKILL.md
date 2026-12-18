---
name: new-focus
description: Scaffold a country focus tree with a root focus and English localisation.
---

# Start a focus tree

1. Verify $ARGUMENTS in `common/country_tags/`. Ask for a missing TAG. Check
   “Files and container” in `.claude/docs/focus-tree-reference.md`. Stop and
   report paths for an existing match, occupied destination or unclear ownership.
2. In `common/national_focus/05_<country_name>.txt`, use that reference's container
   and property order. Set the country filter and `continuous_focus_position`.
   Start with `TAG_start`, an icon, `search_filters` and `ai_will_do`. Log
   `[Root.GetTag]` only with a real reward. No log-only rewards or empty blocks.
3. Add `TAG_start` and `TAG_start_desc` to the country's existing English focus
   file, including a shared file if applicable. Otherwise create
   `localisation/english/MD_focus_<TAG>_l_english.yml` with `l_english:`.
4. Note outstanding icons, shared trees, relative positioning after the root and
   final continuous focus placement. Link the [lifecycle checklist](../../../docs/src/content/resources/focus-tree-lifecycle-checklist.md).
