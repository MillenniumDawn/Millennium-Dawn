"""Tests for `validate_countries.py` (minimum configuration per country tag)."""

import validate_countries as V
from shared.suite import write_under

TAGS = 'AAA = "countries/A.txt"\nBBB = "countries/B.txt"\nCCC = "countries/C.txt"\n'
DEFINITION = "graphical_culture = commonwealth_gfx\ncolor = { 1 2 3 }\n"
LOC = 'l_english:\n AAA:0 "Alpha"\n BBB:0 "Beta"\n CCC:0 "Gamma"\n'
REGISTRY = "commonwealth_gfx\n"
NAME_BLOCK = "{name} = {{\n\tmale = {{\n\t\tnames = {{ X }}\n\t}}\n}}\n"
NAMES = "default = {\n}\n" + "".join(
    NAME_BLOCK.format(name=tag) for tag in ("AAA", "BBB", "CCC")
)
REGIONS = {
    "is_european_nation": ["AAA"],
    "is_asian_nation": ["BBB"],
    "is_american_nation": ["CCC"],
}
REGION_MISSING = (
    "tag '{tag}' is in no power ranking region, so its Power Status never "
    "updates: add it to one region trigger in "
    "common/scripted_triggers/MD_Country_Groups_Triggers.txt"
)


def _block(name, tags):
    members = "".join(f"\t\toriginal_tag = {tag}\n" for tag in tags)
    return f"{name} = {{\n\tOR = {{\n{members}\t}}\n}}\n"


def _trigger_text(regions, omit=()):
    return "".join(
        _block(name, regions.get(name, ()))
        for name in V.REGION_TRIGGERS
        if name not in omit
    )


def _write(
    tmp_path,
    tags=TAGS,
    regions=REGIONS,
    omit=(),
    definitions=("A", "B", "C"),
    definitions_text=DEFINITION,
    histories=("AAA", "BBB", "CCC"),
    flags=("AAA", "BBB", "CCC"),
    top_only=(),
    loc=LOC,
    names: str | None = NAMES,
    registry: str | None = REGISTRY,
    leaders=("AAA", "BBB", "CCC"),
):
    write_under(tmp_path, "common/country_tags/00_countries.txt", tags)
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
    if names is not None:
        write_under(tmp_path, "common/names/00_names.txt", names)
    if registry is not None:
        write_under(tmp_path, "common/graphicalculturetype.txt", registry)
    for tag in leaders:
        write_under(
            tmp_path,
            f"common/scripted_effects/{tag}_political_leaders.txt",
            f"set_leader_{tag} = {{\n\n}}\n",
        )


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
    _write(tmp_path, tags=TAGS + 'dynamic_tags = yes\nDDD = "countries/D.txt"\n')

    assert _run(tmp_path)._issues == []


def test_tag_outside_every_region_is_reported(tmp_path):
    _write(tmp_path, regions={**REGIONS, "is_american_nation": []})

    validator = _run(tmp_path)

    assert _messages(validator, "power-ranking-region-missing") == [
        REGION_MISSING.format(tag="CCC")
    ]
    assert validator._issues[0].file == "common/country_tags/00_countries.txt"
    assert validator._issues[0].line == 3


def test_oceania_alone_is_not_a_region(tmp_path):
    _write(tmp_path)
    write_under(
        tmp_path,
        "common/scripted_triggers/MD_Country_Groups_Triggers.txt",
        _trigger_text({**REGIONS, "is_asian_nation": []})
        + _block("is_oceania_nation", ["BBB"]),
    )

    assert _messages(_run(tmp_path), "power-ranking-region-missing") == [
        REGION_MISSING.format(tag="BBB")
    ]


def test_exempt_tag_needs_no_region(tmp_path):
    _write(tmp_path)
    validator = V.Validator(str(tmp_path))
    tag = sorted(V.REGION_EXEMPT_TAGS)[0]

    validator._check_power_ranking({tag: ("tags.txt", "countries/X.txt", 1)})

    assert validator._issues == []


def test_missing_region_trigger_is_reported_once(tmp_path):
    _write(tmp_path, omit=("is_asian_nation",))

    validator = _run(tmp_path)

    assert [issue.message for issue in validator._issues] == [
        f"region trigger 'is_asian_nation' is not defined in {V.GROUP_TRIGGER_FILE}"
    ]


def test_no_custom_tt_variant_does_not_register(tmp_path):
    _write(tmp_path)
    write_under(
        tmp_path,
        "common/scripted_triggers/MD_Country_Groups_Triggers.txt",
        _trigger_text({**REGIONS, "is_asian_nation": []})
        + _block("is_middle_eastern_nation_no_custom_tt", ["BBB"]),
    )

    assert _messages(_run(tmp_path), "power-ranking-region-missing") == [
        REGION_MISSING.format(tag="BBB")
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


def test_missing_names_block_is_reported(tmp_path):
    _write(tmp_path, names="default = {\n}\n" + NAME_BLOCK.format(name="AAA"))

    validator = _run(tmp_path)

    assert _messages(validator, "country-names-missing") == [
        "tag 'BBB' has no names block in common/names/",
        "tag 'CCC' has no names block in common/names/",
    ]


def test_names_tags_parser():
    assert V._names_tags("default = {\n}\nABC = {\n}\n\tXYZ = {\n}\n") == {"ABC"}


def test_unregistered_culture_warns_at_its_line(tmp_path):
    _write(
        tmp_path,
        definitions_text="color = { 1 2 3 }\ngraphical_culture = missing_gfx\n",
    )

    validator = _run(tmp_path)

    assert (
        _messages(validator, "graphical-culture-unregistered")
        == [
            "graphical culture 'missing_gfx' is not listed in common/graphicalculturetype.txt"
        ]
        * 3
    )
    issues = [
        issue
        for issue in validator._issues
        if issue.category == "graphical-culture-unregistered"
    ]
    assert [issue.line for issue in issues] == [2, 2, 2]
    assert validator.errors_found == 0


def test_missing_registry_is_reported(tmp_path):
    _write(tmp_path, registry=None)

    assert _messages(_run(tmp_path), "graphical-culture-registry-missing") == [
        f"cannot check country graphical cultures because "
        f"{V.CULTURE_REGISTRY} is missing"
    ]


def test_country_cultures_parser_ignores_comments_strings_and_nesting():
    country = (
        "# graphical_culture = commented_gfx\n"
        'name = "text says graphical_culture = quoted_gfx # still text"\n'
        "metadata = { graphical_culture = nested_gfx }\n"
        "graphical_culture = valid_gfx # comment after a real assignment\n"
        'graphical_culture = "quoted_value"\n'
    )

    assert V._country_cultures(country) == [("valid_gfx", 4)]


def test_registered_cultures_ignore_comments_and_quotes():
    assert V._registered_cultures(
        '# ignored_gfx\nregistered_gfx\n"quoted_gfx"\ninvalid-name\n'
    ) == {"registered_gfx"}


def test_missing_leader_effect_is_reported(tmp_path):
    _write(tmp_path, leaders=("AAA", "CCC"))

    validator = _run(tmp_path)

    assert _messages(validator, "country-leader-effect-missing") == [
        "tag 'BBB' has no set_leader_BBB effect in common/scripted_effects/, which "
        "set_leader calls for every static tag; an empty one lets the game generate "
        "the leader"
    ]
    assert validator._issues[0].line == 2


def test_leader_effect_counts_only_top_level_definitions(tmp_path):
    _write(tmp_path, leaders=("AAA", "CCC"))
    write_under(
        tmp_path,
        "common/scripted_effects/other.txt",
        "# set_leader_BBB = {\nwrapper = {\n\tset_leader_BBB = yes\n}\n",
    )

    assert len(_messages(_run(tmp_path), "country-leader-effect-missing")) == 1


def test_leader_effect_parser():
    text = "set_leader_AAA = {\n}\n\tset_leader_BBB = {\n}\nset_leader_USoE = { }\n"

    assert V._leader_effect_tags(text) == {"AAA", "USoE"}
