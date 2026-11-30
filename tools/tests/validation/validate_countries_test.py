"""Tests for `validate_countries.py` (minimum configuration per country tag)."""

import validate_countries as V
from shared.suite import write_under

TAGS = 'AAA = "countries/A.txt"\nBBB = "countries/B.txt"\nCCC = "countries/C.txt"\n'
STATES = (
    "state = {\n\tid = 1\n\tprovinces = { 1 }\n\thistory = {\n"
    "\t\t2000.1.1 = { owner = AAA }\n\t}\n}\n"
    "state = {\n\tid = 2\n\tprovinces = { 2 }\n\thistory = {\n"
    "\t\t2000.1.1 = { owner = BBB }\n\t}\n}\n"
)
REGIONS = {
    "is_european_nation": ["AAA"],
    "is_oceania_nation": ["BBB"],
}


def _trigger_text(regions, omit=()):
    blocks = []
    for name in V.REGION_TRIGGERS:
        if name in omit:
            continue
        members = "".join(
            f"\t\toriginal_tag = {tag}\n" for tag in regions.get(name, ())
        )
        blocks.append(f"{name} = {{\n\tOR = {{\n{members}\t}}\n}}\n")
    return "".join(blocks)


def _write(
    tmp_path,
    tags=TAGS,
    states=STATES,
    regions=REGIONS,
    omit=(),
    definitions=("A", "B", "C"),
    histories=("AAA", "BBB", "CCC"),
    flags=("AAA", "BBB", "CCC"),
):
    write_under(tmp_path, "common/country_tags/00_countries.txt", tags)
    write_under(tmp_path, "history/states/1-A.txt", states)
    write_under(
        tmp_path,
        "common/scripted_triggers/MD_Country_Groups_Triggers.txt",
        _trigger_text(regions, omit),
    )
    for name in definitions:
        write_under(tmp_path, f"common/countries/{name}.txt", "color = { 1 2 3 }\n")
    for tag in histories:
        write_under(tmp_path, f"history/countries/{tag} - {tag}.txt", "capital = 1\n")
    for tag in flags:
        write_under(tmp_path, f"gfx/flags/{tag}.tga", "")


def _run(tmp_path):
    validator = V.Validator(str(tmp_path))
    validator.run_validations()
    return validator


def _messages(validator, category):
    return [issue.message for issue in validator._issues if issue.category == category]


def test_complete_configuration_is_clean(tmp_path):
    _write(tmp_path)

    assert _run(tmp_path)._issues == []


def test_missing_country_definition_is_reported(tmp_path):
    _write(tmp_path, definitions=("A", "C"))

    validator = _run(tmp_path)

    assert _messages(validator, "country-definition-missing") == [
        "tag 'BBB' points at 'countries/B.txt', which is not in common/countries/"
    ]
    assert validator._issues[0].line == 2


def test_missing_history_file_is_reported(tmp_path):
    _write(tmp_path, histories=("AAA", "BBB"))

    validator = _run(tmp_path)

    assert _messages(validator, "country-history-missing") == [
        "tag 'CCC' has no history file in history/countries/"
    ]


def test_tag_without_flag_art_warns(tmp_path):
    _write(tmp_path, flags=("AAA", "BBB"))

    validator = _run(tmp_path)

    assert _messages(validator, "country-flag-missing") == [
        "tag 'CCC' has no flag art in gfx/flags/; only correct if vanilla "
        "supplies the flag"
    ]
    assert validator.errors_found == 0


def test_ideology_flag_alone_is_enough(tmp_path):
    _write(tmp_path, flags=("AAA", "BBB", "CCC_democratic"))

    assert _run(tmp_path)._issues == []


def test_dynamic_tags_are_skipped(tmp_path):
    _write(
        tmp_path,
        tags=TAGS + 'dynamic_tags = yes\nDDD = "countries/D.txt"\n',
        states=STATES + "\nstate = {\n\tid = 3\n\thistory = {\n"
        "\t\t2000.1.1 = { owner = DDD }\n\t}\n}\n",
    )

    assert _run(tmp_path)._issues == []


def test_land_owning_tag_outside_every_region_is_reported(tmp_path):
    _write(tmp_path, states=STATES.replace("owner = BBB", "owner = CCC"))

    validator = _run(tmp_path)

    assert _messages(validator, "power-ranking-region-missing") == [
        "tag 'CCC' owns land but is in no power ranking region, so its Power "
        "Status never updates: add it to one region trigger in "
        "common/scripted_triggers/MD_Country_Groups_Triggers.txt"
    ]
    assert validator._issues[0].file == "history/states/1-A.txt"


def test_landless_tag_needs_no_region(tmp_path):
    _write(tmp_path)

    assert _messages(_run(tmp_path), "power-ranking-region-missing") == []


def test_missing_region_trigger_is_reported_once(tmp_path):
    _write(tmp_path, omit=("is_asian_nation",))

    validator = _run(tmp_path)

    assert [issue.message for issue in validator._issues] == [
        f"region trigger 'is_asian_nation' is not defined in {V.GROUP_TRIGGER_FILE}"
    ]


def test_no_custom_tt_variant_does_not_register(tmp_path):
    _write(tmp_path, regions={"is_european_nation": ["AAA"]})
    write_under(
        tmp_path,
        "common/scripted_triggers/MD_Country_Groups_Triggers.txt",
        _trigger_text({"is_european_nation": ["AAA"]})
        + "is_middle_eastern_nation_no_custom_tt = {\n\tOR = {\n"
        "\t\toriginal_tag = BBB\n\t}\n}\n",
    )

    assert _messages(_run(tmp_path), "power-ranking-region-missing") == [
        "tag 'BBB' owns land but is in no power ranking region, so its Power "
        "Status never updates: add it to one region trigger in "
        "common/scripted_triggers/MD_Country_Groups_Triggers.txt"
    ]


def test_staged_run_ignores_unrelated_changes(tmp_path):
    _write(tmp_path, definitions=("A", "C"))
    validator = V.Validator(str(tmp_path), staged_only=True)
    validator.staged_files = [str(tmp_path / "common" / "ideas" / "x.txt")]
    validator.run_validations()

    assert validator._issues == []


def test_staged_run_checks_a_staged_tag_file(tmp_path):
    _write(tmp_path, definitions=("A", "C"))
    validator = V.Validator(str(tmp_path), staged_only=True)
    validator.staged_files = [
        str(tmp_path / "common" / "country_tags" / "00_countries.txt")
    ]
    validator.run_validations()

    assert len(validator._issues) == 1
