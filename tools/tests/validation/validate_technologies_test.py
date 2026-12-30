"""Tests for `validate_technologies.py` (tech categories and research years)."""

import pytest
import validate_technologies as V

FIXTURE = """technologies = {
\tfoo_1 = {
\t\tcategories = {
\t\t\tCAT_a
\t\t\tCAT_b
\t\t}
\t\tpath = {
\t\t\tleads_to_tech = foo_2
\t\t\tresearch_cost_coeff = 1
\t\t}
\t}
\tfoo_2 = {
\t\tcategories = {
\t\t\tCAT_a
\t\t}
\t}
\tbar_1 = {
\t\tcategories = {
\t\t\tCAT_x
\t\t}
\t\tpath = {
\t\t\tleads_to_tech = baz_1
\t\t\tresearch_cost_coeff = 1
\t\t}
\t}
\tbaz_1 = {
\t\tcategories = {
\t\t\tCAT_y
\t\t}
\t}
}
"""


def _write_fixture(tmp_path):
    tech_dir = tmp_path / "common" / "technologies"
    tech_dir.mkdir(parents=True)
    (tech_dir / "test.txt").write_text(FIXTURE, encoding="utf-8")


def test_same_family_missing_category_flagged(tmp_path):
    _write_fixture(tmp_path)
    v = V.Validator(str(tmp_path))
    v.run_validations()
    assert len(v._issues) == 1
    issue = v._issues[0]
    assert issue.category == "category-missing"
    assert "foo_2" in issue.message
    assert "CAT_b" in issue.message
    assert issue.file.endswith("test.txt")


def test_different_family_branch_not_flagged(tmp_path):
    _write_fixture(tmp_path)
    v = V.Validator(str(tmp_path))
    v.run_validations()
    assert not any("baz_1" in i.message for i in v._issues)


def test_stem():
    assert V.stem("gen_4_large") == V.stem("gen_3_large")
    assert V.stem("nsb_engine_tech_6") == V.stem("nsb_engine_tech_5")
    assert V.stem("AA_upgrade_1") != V.stem("Anti_Air_0")
    assert V.stem("countermeasures_1") != V.stem("air_weapons_1")


def test_no_tech_dir_is_a_clean_pass(tmp_path):
    v = V.Validator(str(tmp_path))
    v.run_validations()
    assert v._issues == []


def test_unreadable_tech_file_is_skipped(tmp_path):
    _write_fixture(tmp_path)
    (tmp_path / "common" / "technologies" / "broken.txt").mkdir()

    v = V.Validator(str(tmp_path))
    v.run_validations()

    assert [i.message for i in v._issues if "CAT_b" in i.message]


def test_staged_mode_reports_only_staged_files(tmp_path, monkeypatch):
    _write_fixture(tmp_path)
    other = tmp_path / "common" / "technologies" / "other.txt"
    other.write_text("technologies = {\n\tqux_1 = {\n\t}\n}\n", encoding="utf-8")
    monkeypatch.setenv("MD_STAGED_FILES", "common/technologies/other.txt")

    v = V.Validator(str(tmp_path), staged_only=True)
    v.run_validations()

    assert v._issues == []


def test_staged_mode_still_reports_the_staged_file(tmp_path, monkeypatch):
    _write_fixture(tmp_path)
    monkeypatch.setenv("MD_STAGED_FILES", "common/technologies/test.txt")

    v = V.Validator(str(tmp_path), staged_only=True)
    v.run_validations()

    assert [i.category for i in v._issues] == ["category-missing"]


def test_path_for_scans_every_file_and_falls_back_to_empty():
    file_techs = {"a.txt": ["one"], "b.txt": ["two"]}
    assert V._path_for("two", file_techs) == "b.txt"
    assert V._path_for("missing", file_techs) == ""


_GRAND = (
    "alpha = {\n\tfolder = air\n\ttracks = {\n\t\tone\n\t\ttwo\n\t\ttwo\n\t}\n}\n"
    "beta = {\n\tfolder = air\n\ttracks = {\n\t\tone\n\t}\n}\n"
)
_BRANCH = "\t\tAND = {\n\t\t\thas_doctrine = %s\n\t\t\tOR = {\n%s\t\t\t}\n\t\t}\n"
_CHECK = "\t\t\t\tNOT = { has_subdoctrine_in_track = %s }\n"


def _slot_trigger(*branches):
    body = "".join(
        _BRANCH % (name, "".join(_CHECK % t for t in tracks))
        for name, tracks in branches
    )
    return (
        "has_free_air_doctrine_slot = {\n\tOR = {\n"
        "\t\thas_selected_air_grand_doctrine = no\n" + body + "\t}\n}\n"
    )


_MATCHING = _slot_trigger(("alpha", ["one", "two"]), ("beta", ["one"]))

# case: (grand doctrine file, scripted trigger file, finding fragments).
# The baseline lists track two twice for alpha, which must still pass.
_SLOT_CASES = {
    "matching": (_GRAND, _MATCHING, []),
    "new grand doctrine": (
        _GRAND + "gamma = {\n\tfolder = air\n\ttracks = {\n\t\tthree\n\t}\n}\n",
        _MATCHING,
        ["'gamma' has no branch"],
    ),
    "new track": (
        _GRAND.replace("\t\tone\n\t}\n}\n", "\t\tone\n\t\tfour\n\t}\n}\n"),
        _MATCHING,
        ["'beta' has track 'four'"],
    ),
    "missing track": (
        _GRAND,
        _slot_trigger(("alpha", ["one"]), ("beta", ["one"])),
        ["'alpha' has track 'two'"],
    ),
    "stale track": (
        _GRAND,
        _slot_trigger(("alpha", ["one", "two"]), ("beta", ["one", "two"])),
        ["track 'two' for grand doctrine 'beta'"],
    ),
    "unknown branch": (
        _GRAND,
        _slot_trigger(("alpha", ["one", "two"]), ("beta", ["one"]), ("delta", ["one"])),
        ["has a branch for grand doctrine 'delta'"],
    ),
    "repeated branch": (
        _GRAND,
        _slot_trigger(("alpha", ["one", "two"]), ("beta", ["one"]), ("beta", ["one"])),
        ["repeats grand doctrine 'beta'"],
    ),
    "missing trigger": (
        _GRAND,
        "other_trigger = {\n\talways = yes\n}\n",
        ["is missing"],
    ),
    "unmapped folder": (
        _GRAND + "gamma = {\n\tfolder = space\n\ttracks = {\n\t\tone\n\t}\n}\n",
        _MATCHING,
        ["folder 'space', which has no free-slot trigger"],
    ),
    "unreadable shape": (
        _GRAND,
        _MATCHING.replace("NOT = { has_subdoctrine_in_track = two }", "always = yes"),
        ["cannot read"],
    ),
}


def _write_doctrines(root, grand, triggers):
    grand_dir = root / "common" / "doctrines" / "grand_doctrines"
    trigger_dir = root / "common" / "scripted_triggers"
    grand_dir.mkdir(parents=True)
    trigger_dir.mkdir(parents=True)
    (grand_dir / "air.txt").write_text(grand, encoding="utf-8")
    (trigger_dir / "doctrines.txt").write_text(triggers, encoding="utf-8")


@pytest.mark.parametrize(
    "grand, triggers, expected", _SLOT_CASES.values(), ids=_SLOT_CASES
)
def test_free_doctrine_slot_trigger(tmp_path, grand, triggers, expected):
    _write_doctrines(tmp_path, grand, triggers)

    v = V.Validator(str(tmp_path))
    v.run_validations()

    messages = [i.message for i in v._issues]
    assert len(messages) == len(expected), messages
    for fragment, message in zip(expected, messages):
        assert fragment in message
    assert all(i.category == "doctrine-slot-trigger" for i in v._issues)


def test_free_doctrine_slot_reads_unstaged_files_in_staged_mode(tmp_path, monkeypatch):
    _write_doctrines(tmp_path, _GRAND, _slot_trigger(("alpha", ["one", "two"])))
    monkeypatch.setenv("MD_STAGED_FILES", "common/national_focus/other.txt")

    v = V.Validator(str(tmp_path), staged_only=True)
    v.run_validations()

    assert [i.message for i in v._issues] == [
        "grand doctrine 'beta' has no branch in 'has_free_air_doctrine_slot': add"
        " one that checks each of its tracks"
    ]


def _header(year, x, y):
    return (
        f'instantTextBoxType = {{ name = "h" position = {{ x = {x} y = {y} }} '
        f'text = "{year}" }}\n'
    )


def _folder(*children, layout="LEFT"):
    grid = (
        'gridboxtype = { name = "root_tree" position = { x = 100 y = 100 } '
        f'slotsize = {{ width = 70 height = 70 }} format = "{layout}" }}\n'
    )
    return (
        'containerWindowType = {\n name = "test_folder"\n position = { x = 0 y = 47 }\n'
        f"{grid}{''.join(children)}}}\n"
    )


def _tech(year, position, name="child"):
    start = f"\t\tstart_year = {year}\n" if year else ""
    return (
        f"\t{name} = {{\n{start}"
        f"\t\tfolder = {{ name = test_folder position = {{ {position} }} }}\n\t}}\n"
    )


def _run_years(tmp_path, gui, tech, staged=None, monkeypatch=None):
    """Return the year findings for *tech*, a child of the grid's root tech."""
    root = "\troot = {\n\t\tpath = { leads_to_tech = child }\n\t}\n"
    files = {
        "common/technologies/test.txt": (
            f"technologies = {{\n\t@2015 = 4\n\t@2025 = 8\n{root}{tech}}}\n"
        ),
        "interface/countrytechtreeview.gui": gui,
    }
    for rel, text in files.items():
        if text is not None:
            path = tmp_path / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    if staged:
        monkeypatch.setenv("MD_STAGED_FILES", staged)
    v = V.Validator(str(tmp_path), staged_only=bool(staged))
    v.run_validations()
    return [(i.category, i.file, i.line) for i in v._issues]


_ACROSS = (_header(2015, 380, 50), _header(2025, 660, 50))
_DOWN = (_header(2015, 20, 380), _header(2025, 20, 660))
_NESTED = (
    'containerWindowType = { name = "years" position = { x = 300 y = 0 }\n'
    f"{_header(2015, 80, 50)}{_header(2025, 360, 50)}}}\n"
)
_TWICE = (*_ACROSS, _header(2035, 660, 50))
_BAD_YEAR = [("tech-year-header", "common/technologies/test.txt", 7)]
_BAD_POSITION = [("tech-year-position", "common/technologies/test.txt", 7)]
_BAD_HEADER = [("tech-year-header-conflict", "interface/countrytechtreeview.gui", 7)]

# case: (tech tree GUI, tech, expected findings)
_YEAR_CASES = {
    "year matches header": (_folder(*_ACROSS), _tech(2025, "x = 0 y = @2025"), []),
    "constant named after the wrong header": (
        _folder(_header(2025, 380, 50), _header(2035, 660, 50)),
        _tech(2015, "x = 0 y = @2015"),
        _BAD_YEAR,
    ),
    "year without a header of its own": (
        _folder(*_ACROSS),
        _tech(2005, "x = 0 y = 4"),
        _BAD_YEAR,
    ),
    "years run down": (
        _folder(*_DOWN, layout="UP"),
        _tech(2015, "x = 0 y = 8"),
        _BAD_YEAR,
    ),
    "years run down a sideways grid": (
        _folder(*_DOWN),
        _tech(2015, "x = 8 y = 0"),
        _BAD_YEAR,
    ),
    "headers in a nested window": (
        _folder(_NESTED),
        _tech(2015, "x = 0 y = 8"),
        _BAD_YEAR,
    ),
    "five years off is between rows": (
        _folder(*_ACROSS),
        _tech(2020, "x = 0 y = 8"),
        [],
    ),
    "header out of reach": (_folder(*_ACROSS), _tech(1965, "x = 0 y = 6"), []),
    "conflicting headers report once": (
        _folder(*_TWICE),
        _tech(2035, "x = 0 y = 8"),
        _BAD_HEADER,
    ),
    "no start year": (_folder(*_ACROSS), _tech(None, "x = 0 y = 8"), []),
    "undefined constant": (_folder(*_ACROSS), _tech(2085, "x = 0 y = @2085"), []),
    "tech outside every grid": (
        _folder(*_ACROSS),
        _tech(2015, "x = 0 y = 8", name="loner"),
        [],
    ),
    "folder without headers": (_folder(), _tech(2015, "x = 0 y = 8"), []),
    "constant names another year on the row axis": (
        None,
        _tech(2020, "x = 0 y = @2025"),
        _BAD_POSITION,
    ),
    "constant names another year on the column axis": (
        None,
        _tech(2020, "x = @2025 y = 0"),
        _BAD_POSITION,
    ),
    "constant without a start year": (None, _tech(None, "x = 0 y = @2025"), []),
    "no tech tree GUI": (None, _tech(2015, "x = 0 y = 8"), []),
}


@pytest.mark.parametrize(
    "gui, tech, expected", _YEAR_CASES.values(), ids=_YEAR_CASES.keys()
)
def test_start_year_matches_header(tmp_path, gui, tech, expected):
    assert _run_years(tmp_path, gui, tech) == expected


# case: (staged file, expected findings)
_STAGED_YEAR_CASES = {
    "tech file": ("common/technologies/test.txt", _BAD_YEAR),
    "tech tree GUI": ("interface/countrytechtreeview.gui", _BAD_HEADER + _BAD_YEAR),
    "neither": ("interface/other.gui", []),
}


@pytest.mark.parametrize(
    "staged, expected", _STAGED_YEAR_CASES.values(), ids=_STAGED_YEAR_CASES.keys()
)
def test_staged_year_checks(tmp_path, monkeypatch, staged, expected):
    findings = _run_years(
        tmp_path,
        _folder(*_TWICE),
        _tech(2015, "x = 0 y = 8"),
        staged=staged,
        monkeypatch=monkeypatch,
    )
    assert findings == expected
