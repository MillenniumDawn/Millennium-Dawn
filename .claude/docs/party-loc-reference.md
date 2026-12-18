# Party Localisation Reference

Read [Adding Subideology Parties](../../docs/src/content/resources/scripted-effects-reference.md#adding-subideology-parties)
through the slot table. It covers key order, icons, hooks, flag variants and history.
For generic labels use `localisation/english/0_political_system_l_english.yml`.

## Verification

Leave validation to CI unless requested. `python tools/validation/validate_party_loc.py --tag TAG`
checks format, paired keys and hooks, icon agreement, case and duplicate gates.
It does not require every slot to be filled.

- Check every `£sprite` against `interface/` and the referenced DDS. Preserve
  leading spaces, BOM, alphabetical TAG blocks and slot order.
- Compare the original tag in every copied hook with the intended country. Two
  valid tags can still be swapped. Check the history indices and any leader gates.
- Confirm the politics view in a fresh campaign and after `event <id>` for each
  identity change. Report untested cases.
