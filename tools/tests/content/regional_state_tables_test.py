"""Keep the state IDs in paired regional trigger tables from drifting silently."""

import re
from collections import Counter

from shared.paths import REPO_ROOT
from shared_utils import iter_statement_ops, read_script

# These are existing, unadjudicated differences from #7059, not new eligibility
# rules. The UK and Kalmar ownership predicates feed achievements; changing the
# sets needs content-owner review. Each exception is directional and exact.
# Values are (membership only, ownership only).
_PENDING_REVIEW = {
    "is_uk_state": ({824}, set()),
    "is_denmark_state": (set(), {1161, 1162}),
    "is_kalmar_union_state": (set(), {1161, 1162}),
}


def _named_blocks(text):
    blocks = {}
    for name, op, _, body in iter_statement_ops(text):
        if op == "=" and body is not None:
            assert name not in blocks, f"duplicate definition: {name}"
            blocks[name] = body
    return blocks


def _literal_ids(body, field):
    term = rf"\b{field}\s*=\s*(\d+)\b"
    assert re.fullmatch(rf"(?:\s*{term})+\s*", body), f"expected literal {field} list"
    return [int(value) for value in re.findall(term, body)]


def _one_block(body, name):
    rows = list(iter_statement_ops(body))
    assert len(rows) == 1, f"expected one {name} block"
    key, op, _, inner = rows[0]
    assert (key, op) == (name, "=") and inner is not None, f"expected {name} = {{...}}"
    return inner


def _ownership_ids(body):
    # Nepal and Bhutan require ANY of their enumerated states; the other
    # regions require ALL. Compare only enumerated IDs, not trigger semantics.
    if body.lstrip().startswith("owns_any_state_of"):
        tokens = _one_block(body, "owns_any_state_of").split()
        assert tokens and all(token.isdecimal() for token in tokens)
        return [int(token) for token in tokens]
    return _literal_ids(body, "owns_state")


def _inventory(members, owners):
    differences = {}
    duplicates = {}
    for name, body in members.items():
        owner = name + "_owned"
        if owner not in owners:
            continue  # Do not infer a partner for a differently named predicate.
        member_ids = _literal_ids(_one_block(body, "OR"), "state")
        owner_ids = _ownership_ids(owners[owner])
        for key, ids in ((name, member_ids), (owner, owner_ids)):
            repeated = sorted(i for i, count in Counter(ids).items() if count > 1)
            if repeated:
                duplicates[key] = repeated
        left, right = set(member_ids), set(owner_ids)
        if left != right:
            differences[name] = (left - right, right - left)
    return differences, duplicates


def test_paired_regional_state_inventories():
    directory = REPO_ROOT / "common/scripted_triggers"
    members = _named_blocks(read_script(str(directory / "MD_regional_triggers.txt")))
    owners = _named_blocks(
        read_script(str(directory / "MD_regional_owned_triggers.txt"))
    )
    paired = {name for name in members if name + "_owned" in owners}
    # Preserve the existing one-sided names. A rename or deleted partner must
    # not silently take a formerly paired region out of this test.
    assert members.keys() - paired == {"is_caribbean_island_states"}
    assert owners.keys() - {name + "_owned" for name in paired} == {
        "any_brazilian_amazon_state_owned",
        "is_england_states_owned",
        "is_france_states_owned",
        "is_ireland_states_owned",
        "is_usa_state_mainland_owned",
    }
    differences, duplicates = _inventory(members, owners)
    assert not duplicates, duplicates
    assert differences == _PENDING_REVIEW


def test_drift_is_directional_and_duplicates_do_not_disappear_in_sets():
    members = {
        "known": "OR={state=1 state=2}",
        "new": "OR={state=7 state=7}",
        "no_partner": "OR={state=9}",
    }
    owners = {
        "known_owned": "owns_state=1",
        "new_owned": "owns_any_state_of={7 8 8}",
        "other": "owns_state=9",
    }
    differences, duplicates = _inventory(members, owners)
    assert differences == {"known": ({2}, set()), "new": (set(), {8})}
    assert duplicates == {"new": [7], "new_owned": [8]}
