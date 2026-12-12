# Land Order of Battle Design

Do not field standalone artillery divisions. The AI assigns them to the front like any other division, where they cannot hold the line and lose their equipment. Represent independent artillery regiments and corps artillery by keeping their equipment in storage or assigning artillery to a combined-arms template.

## Review the template, not its name

- Check the `regiments` block. Towed, self-propelled, and rocket artillery are fire support, not maneuver battalions. Adding air defense, recon, or other support does not make them a front-line unit.
- Keep templates that already combine artillery with maneuver battalions, even if the historical name says artillery. Do not add a token infantry battalion just to keep a separate artillery counter.
- Apply the same rule to templates granted by scripted reinforcements or used by AI production, not just starting units.

## Retire a standalone artillery unit

1. Remove its deployments and then its template. Search for `create_unit`, `load_oob`, and other references to the deleted template, including event and decision OOBs. Check both No Step Back and non-NSB history before assuming the files match.
2. In the same OOB's `instant_effect`, move the assigned equipment to `add_equipment_to_stockpile`. Sum by type, variant, and producer, including small arms, vehicles, and other support equipment. Add to an existing entry only if those fields match. Use the former `creator` as `producer`, or `owner` when there was no `creator`. Convert `version_name` to `variant_name` for a named variant.
3. Keep stock already in storage. For units equipped by `start_equipment_factor` rather than explicit assignments, check the battalions' equipment requirements before deciding what belongs in storage. Do not count both the full template and its explicit loadout.

See [OOB and Equipment Variants](oob-variants-reference.md) for DLC-specific type IDs and variant rules.
