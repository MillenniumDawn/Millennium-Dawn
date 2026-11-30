"""Tests for `validate_countries.py` (minimum configuration per country tag)."""

import validate_countries as V
from shared.suite import write_under

TAGS = 'AAA = "countries/A.txt"\nBBB = "countries/B.txt"\nCCC = "countries/C.txt"\n'
DEFINITION = "graphical_culture = commonwealth_gfx\ncolor = { 1 2 3 }\n"
LOC = 'l_english:\n AAA:0 "Alpha"\n BBB:0 "Beta"\n CCC:0 "Gamma"\n'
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
    definitions_text=DEFINITION,
    histories=("AAA", "BBB", "CCC"),
    flags=("AAA", "BBB", "CCC"),
    top_only=(),
    loc=LOC,
):
    write_under(tmp_path, "common/country_tags/00_countries.txt", tags)
    write_under(tmp_path, "history/states/1-A.txt", states)
    write_under(
        tmp_path,
        "common/scripted_triggers/MD_Country_Groups_Triggers.txt",
        _trigger_text(regions, omit),
    )
    for name in definitions:
        write_under(tmp_path, f"common/countries/{name}.txt", definitions_text)
    for tag in histories:
        write_under(tmp_path, f"history/countries/{tag} - {tag}.txt", "capital = 1\n")
    for tag in flags:
        for size in ("", "medium", "small"):
            write_under(
                tmp_path, f"gfx/flags/{size + '/' if size else ''}{tag}.tga", ""
            )
    for tag in top_only:
        write_under(tmp_path, f"gfx/flags/{tag}.tga", "")
    write_under(tmp_path, "localisation/english/test_l_english.yml", loc)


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


def test_missing_graphical_culture_warns(tmp_path):
    _write(tmp_path, definitions_text="color = { 1 2 3 }\n")

    validator = _run(tmp_path)

    assert _messages(validator, "country-culture-missing") == [
        "tag 'AAA' has no graphical_culture in common/countries/A.txt",
        "tag 'BBB' has no graphical_culture in common/countries/B.txt",
        "tag 'CCC' has no graphical_culture in common/countries/C.txt",
    ]
    assert validator.errors_found == 0


def test_missing_history_file_is_reported(tmp_path):
    _write(tmp_path, histories=("AAA", "BBB"))

    validator = _run(tmp_path)

    assert _messages(validator, "country-history-missing") == [
        "tag 'CCC' has no history file in history/countries/"
    ]


def _flag_folder(size):
    return f"gfx/flags/{size}/" if size else "gfx/flags/"


def test_tag_without_flag_art_warns(tmp_path):
    _write(tmp_path, flags=("AAA", "BBB"))

    validator = _run(tmp_path)

    assert _messages(validator, "country-flag-missing") == [
        f"tag 'CCC' has no flag art in {_flag_folder(size)}; only correct if vanilla "
        "supplies the flag"
        for size in ("", "medium", "small")
    ]
    assert validator.errors_found == 0


def test_missing_one_flag_size_warns(tmp_path):
    _write(tmp_path, flags=("AAA", "BBB"), top_only=("CCC",))

    assert _messages(_run(tmp_path), "country-flag-missing") == [
        f"tag 'CCC' has no flag art in {_flag_folder(size)}; only correct if vanilla "
        "supplies the flag"
        for size in ("medium", "small")
    ]


def test_missing_name_loc_is_reported(tmp_path):
    _write(tmp_path, loc=LOC.replace(' CCC:0 "Gamma"\n', ""))

    validator = _run(tmp_path)

    assert _messages(validator, "country-name-missing") == [
        "tag 'CCC' has no English localisation key in localisation/english/"
    ]


def test_duplicate_tag_is_reported(tmp_path):
    _write(tmp_path, tags=TAGS + 'AAA = "countries/A.txt"\n')

    validator = _run(tmp_path)

    assert _messages(validator, "country-tag-duplicate") == [
        "tag 'AAA' is already defined at common/country_tags/00_countries.txt:1"
    ]


def test_reserved_tag_is_reported(tmp_path):
    _write(tmp_path, tags=TAGS + 'NOT = "countries/A.txt"\n')

    assert _messages(_run(tmp_path), "country-tag-reserved") == [
        "'NOT' is a script keyword, not a country tag"
    ]


def test_numeric_tag_is_reported(tmp_path):
    _write(tmp_path, tags=TAGS + '123 = "countries/A.txt"\n')

    assert _messages(_run(tmp_path), "country-tag-numeric") == [
        "'123' is all digits, which reads as a state id"
    ]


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
