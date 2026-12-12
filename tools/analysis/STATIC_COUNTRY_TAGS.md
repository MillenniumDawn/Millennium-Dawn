# Audit static country tags

Run from a clean Millennium Dawn checkout with `common/`, `events/`, and
`history/` present:

```sh
python tools/analysis/audit_static_country_tags.py --summary
python tools/analysis/audit_static_country_tags.py > static-country-tags.json
```

The **Static country tag audit** workflow also publishes the JSON with evidence
paths and line numbers. Neither path modifies game content or checks native
HOI4 reachability.

- **Ownership or script:** Direct history ownership/control or a literal effect
  pointing to the tag. Keep pending gameplay review; an effect could be gated
  off, or the target might need to exist already.
- **Referenced by gameplay:** A tag used as a template, dynamic country identity,
  producer, claim holder, explicit country ID, or relationship target. Keep
  even when it never owns territory.
- **Core without literal activation:** A core exists but no literal
  ownership/release candidate was found. Keep until generic release behavior
  and the intended use of the core are checked.
- **Cosmetic without literal activation:** Review replacing the static
  definition with a cosmetic identity. This is not automatic approval.
- **Self-cosmetic without literal activation:** The tag sets its own cosmetic
  identity in country history, but the scan found no other adopter.
- **No literal activation:** Review, not permission to remove. The JSON includes
  direct references to inspect. Trigger and localization references alone do
  not prove a tag can appear.

The census scans literal assignments, including those inside scripted effect
definitions, not call reachability. It reports unbound or symbolic release
operands separately; it does not resolve aliases, event targets, variables, or
generic engine release behavior. It does not scan external vanilla/DLC,
localization keys, or IDs composed from a tag prefix. Review those dependencies,
runtime behavior, and the intended design before removing any tag. A missing
tracked script or parse error means the scan cannot establish a negative.
