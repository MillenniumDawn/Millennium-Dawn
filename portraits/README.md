# Generic Portraits

Millennium Dawn uses generic portraits from all over the world of real people. This includes semi-famous people, politicians from smaller towns, and more. This is in no way, shape, or form a slight against anything, but rather a way to have more accurate people be in charge of nations.

## Important Information

When defining additional portraits such as new generic portraits for anything that is not a politician, you need to define a spriteType in [interface/MD_portraits.gfx](../interface/MD_portraits.gfx) for whatever type of character.

Portraits are 156x210 pixels. Every generic general and admiral also needs a 38x51 small version: add a `<name>_small` sprite whose texture sits in a `small/` folder next to the large one, as the existing generic generals do. `validate_gfx_references.py` reports any that are missing.
