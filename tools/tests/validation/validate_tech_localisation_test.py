"""Tests for `validate_tech_localisation.py`."""

import pytest
from shared.suite import write_under
from validate_tech_localisation import Validator

_FOLDER = "\t\tfolder = { name = f position = { x = 1 y = 1 } }\n"
_FULL = ' a_tech: "A"\n a_tech_desc: "About A."\n'


def _messages(tmp_path, body, loc, before=""):
    """Run the check on one tech file and return its messages."""
    write_under(
        tmp_path,
        "common/technologies/test.txt",
        f"{before}technologies = {{\n{body}}}\n",
    )
    write_under(tmp_path, "localisation/english/t_l_english.yml", "l_english:\n" + loc)
    validator = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.run_validations()
    assert {i.category for i in validator._issues} <= {"missing-tech-loc"}
    return [issue.message for issue in validator._issues]


def _tech(name, inner="", folder=_FOLDER):
    return f"\t{name} = {{\n{folder}{inner}\t}}\n"


@pytest.mark.parametrize(
    "loc, expected",
    [
        (_FULL, []),
        (
            ' a_tech: "A"\n a_tech_desc: "" # later\n',
            ["Technology 'a_tech' has an empty loc key 'a_tech_desc'"],
        ),
        (
            ' a_tech_desc: "About A."\n',
            ["Technology 'a_tech' has no loc key 'a_tech'"],
        ),
    ],
    ids=["complete", "empty description", "no name"],
)
def test_own_keys(tmp_path, loc, expected):
    assert _messages(tmp_path, _tech("a_tech"), loc) == expected


@pytest.mark.parametrize(
    "loc, expected",
    [
        (' gun_1: "G"\n gun_1_desc: "g"\n gun_2: "H"\n gun_2_desc: "h"\n', []),
        (
            ' gun_1: "G"\n gun_1_desc: ""\n gun_2: "H"\n gun_2_desc: "h"\n',
            [
                "Technology 'a_tech' has no loc key 'a_tech_desc', "
                "nor text for gun_1_desc"
            ],
        ),
        (
            ' gun_1: "G"\n gun_1_desc: "g"\n gun_2: "H"\n gun_2_desc: "h"\n'
            ' a_tech_desc: ""\n',
            ["Technology 'a_tech' has an empty loc key 'a_tech_desc'"],
        ),
    ],
    ids=["all named", "one without text", "empty own key wins"],
)
def test_text_falls_back_to_the_enabled_equipment(tmp_path, loc, expected):
    body = _tech(
        "a_tech", "\t\tenable_equipments = {\n\t\t\tgun_1\n\t\t\tgun_2\n\t\t}\n"
    )
    assert _messages(tmp_path, body, loc) == expected


def test_hidden_techs_are_skipped_and_sub_techs_are_not(tmp_path):
    body = (
        _tech("a_tech", "\t\tsub_technologies = { a_sub unknown_sub }\n")
        + _tech("a_sub", "\t\tsub_technologies = { a_sub }\n", folder="")
        + _tech("a_hidden", folder="")
    )
    assert _messages(tmp_path, body, _FULL, before="other = {\n\tx = { }\n}\n") == [
        "Technology 'a_sub' has no loc key 'a_sub'",
        "Technology 'a_sub' has no loc key 'a_sub_desc'",
    ]


def test_empty_country_override_is_flagged(tmp_path):
    body = _tech("a_tech", "\t\tenable_equipments = { gun_1 }\n")
    loc = _FULL + (
        ' TST_gun_1: "Test Gun"\n TST_gun_1_desc: ""\n TST_a_tech_desc: ""\n'
        ' TST_other_desc: ""\n'
    )
    assert _messages(tmp_path, body, loc) == [
        "Country override 'TST_a_tech_desc' is empty and hides text",
        "Country override 'TST_gun_1_desc' is empty and hides text",
    ]


def test_no_tech_files_is_a_clean_pass(tmp_path):
    validator = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.run_validations()
    assert validator._issues == []
