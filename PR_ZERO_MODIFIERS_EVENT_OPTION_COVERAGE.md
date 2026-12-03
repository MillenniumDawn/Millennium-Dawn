# Pull Request

## Title
Remove zero-value modifiers and document event option coverage

## Description
### Summary
- Remove ten zero-valued modifiers that have no gameplay effect.
- Document and register the caller-guaranteed option coverage for `TUR_flavor_event.5`, `sov_other.9`, `sov_other.13`, and `sov_nationalists.53` so the validator can recognize that every possible receiver has a matching option.

### Validation
- `git diff --check`
- Parsed `validation_config.json` successfully.
- Tests were not run.

# Commit

## Subject
Remove zero-value modifiers and document event option coverage

## Body
- Remove inert zero-valued equipment and license modifiers.
- Document the receiver coverage for four gated events and add their validator exemptions.