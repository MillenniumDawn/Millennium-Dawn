---
name: party-names
description: Add or rework political party names, icons, subideology localisation and hooks for a country.
---

TAGs: $ARGUMENTS. Read `.claude/docs/party-loc-reference.md` first. Split batches
over five TAGs into separate branches and say so up front.

## Defaults

- Require a TAG or an explicitly named open tracker. If only a tracker is given,
  verify its scope and take the first unchecked TAG. Stop if none remain.
  Otherwise ask for a TAG. Branch per `AGENTS.md`.
- Gate verified identity changes, never a founding alone.
- Slot 23: the monarchist party while out of power, and the royal house when
  `check_variable = { ruling_party = 23 }`.
- PR title: "Standardize party localisation for TAG[, TAG]". Only update the
  supplied tracker's matching boxes. Do not close a tracker for one batch.
- For player-facing party changes, extend the shared Content entry per the
  [changelog rules](../changelog/SKILL.md).

## Steps

1. Inventory what exists:

   ```bash
   grep -n "^ TAG\." localisation/english/MD_politics_view_parties_l_english.yml
   grep -n "localization_key = TAG\." common/scripted_localisation/00_MD_politicsview_scripted_localisation.txt
   grep -n 'name = "GFX_TAG_' interface/MD_parties_icons.gfx
   rg -n 'party_pop_array' history/countries -g 'TAG - *.txt'
   ```

   Report which slots are filled, which names lack the `£ICON (ABBRV) - Name` form,
   which `_desc` values are empty, and which keys have no hook and are already dead.

2. Research the country's real parties for 2000 to 2025 and map them to slots: native
   name and transliteration, abbreviation, ideology, and two or three concrete facts.
   Use verifiable sources only: Wikipedia and its references, the party's site, the
   electoral commission or parliament, and reputable news archives. Drop any claim you
   cannot verify, and leave a slot generic when there is no real counterpart. Plan a
   flag-gated pair for each identity change. Recheck parties, slot fit and dates
   against sources. When delegating, use one researcher per tag and a fresh verifier.

3. Confirm the slot mapping, and the slots left generic, before writing.

4. Check sprites: tag sprite or generic for each party. Verify each `£name` resolves in
   `interface/`.

5. Write the English keys and hooks per the reference. Use its flag-gated pattern
   for identity changes. Allocate the next free event ID, schedule in
   `trigger_year_YYYY_events` with `days` (`random_days` if only the month is known),
   and add two or three factual sentences in the country's English focus file.
   Move popularity only when a merger empties a slot.

6. Recheck ENG/HOL style, `19xx` years and batch size. Follow the reference's
   verification checklist. Report in-game checks not run.
