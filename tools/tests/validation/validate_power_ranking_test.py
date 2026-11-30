"""Tests for `validate_power_ranking.py` (every land-owning tag has a region)."""

import validate_power_ranking as V
from shared.suite import write_under

TAGS = (
    'AAA = "countries/A.txt"\n' 'BBB = "countries/B.txt"\n' 'CCC = "countries/C.txt"\n'
)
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


def _write(tmp_path, tags=TAGS, states=STATES, regions=REGIONS, omit=()):
    write_under(tmp_path, "common/country_tags/00_countries.txt", tags)
    write_under(tmp_path, "history/states/1-A.txt", states)
    write_under(
        tmp_path,
        "common/scripted_triggers/MD_Country_Groups_Triggers.txt",
        _trigger_text(regions, omit),
    )


def _run(tmp_path):
    validator = V.Validator(str(tmp_path))
    validator.run_validations()
    return validator


def test_tag_owning_land_outside_every_region_is_reported(tmp_path):
    _write(tmp_path, states=STATES.replace("owner = BBB", "owner = CCC"))

    validator = _run(tmp_path)

    assert len(validator._issues) == 1
    issue = validator._issues[0]
    assert issue.category == "power-ranking-region-missing"
    assert "'CCC'" in issue.message
    assert issue.file == "history/states/1-A.txt"


def test_tag_in_the_oceania_list_is_clean(tmp_path):
    _write(tmp_path)

    assert _run(tmp_path)._issues == []


def test_landless_tag_is_exempt(tmp_path):
    _write(tmp_path)

    validator = _run(tmp_path)

    assert validator._issues == []


def test_dynamic_tag_owning_land_is_exempt(tmp_path):
    _write(
        tmp_path,
        tags=TAGS + 'dynamic_tags = yes\nDDD = "countries/D.txt"\n',
        states=STATES + "\nstate = {\n\tid = 3\n\thistory = {\n"
        "\t\t2000.1.1 = { owner = DDD }\n\t}\n}\n",
    )

    assert _run(tmp_path)._issues == []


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

    validator = _run(tmp_path)

    assert [issue.message.split("'")[1] for issue in validator._issues] == ["BBB"]


def test_staged_run_ignores_unrelated_changes(tmp_path):
    _write(tmp_path)
    validator = V.Validator(str(tmp_path), staged_only=True)
    validator.staged_files = [str(tmp_path / "common" / "ideas" / "x.txt")]
    validator.run_validations()

    assert validator._issues == []


def test_staged_run_checks_a_staged_tag_file(tmp_path):
    _write(tmp_path, states=STATES.replace("owner = BBB", "owner = CCC"))
    validator = V.Validator(str(tmp_path), staged_only=True)
    validator.staged_files = [
        str(tmp_path / "common" / "country_tags" / "00_countries.txt")
    ]
    validator.run_validations()

    assert len(validator._issues) == 1
