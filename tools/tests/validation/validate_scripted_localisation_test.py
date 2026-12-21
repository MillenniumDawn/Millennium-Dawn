"""Focused regressions for scripted-localisation invocation scanning."""

from pathlib import Path

import validate_scripted_localisation as V
from shared.suite import write_under


def _scan_loc_tokens(text, is_scripted_loc_file, defined_names=None):
    """The token scan as the used-localisation worker composes it."""
    bracketed, explicit = V._scan_loc_token_candidates(text, is_scripted_loc_file)
    return (
        V._filter_bracket_loc_candidates(bracketed, defined_names or set()) | explicit
    )


def test_scripted_loc_keeps_and_reports_undefined_bracketed_invocation(tmp_path):
    loc_dir = tmp_path / "common" / "scripted_localisation"
    loc_dir.mkdir(parents=True)
    path = loc_dir / "test.txt"
    path.write_text(
        "defined_text = { name = Wrapper text = { localization_key = [MissingNestedLoc] } }\n"
    )

    used, paths = V.process_file_for_used_localisations(
        (str(path), {"Wrapper"}, False, str(tmp_path))
    )
    assert used == ["MissingNestedLoc"]

    validator = V.Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_missing_scripted_localisations([], ["Wrapper"], used, paths)
    assert len(validator._issues) == 1
    assert validator._issues[0].category == "missing-scripted-loc"
    assert "missingnestedloc" in validator._issues[0].message.lower()


def test_gfx_icon_check_accepts_bare_sprite_names(tmp_path):
    interface = tmp_path / "interface"
    interface.mkdir()
    (interface / "icons.gfx").write_text(
        "spriteTypes = {\n\tspriteType = { name = GFX_bare_icon }\n}\n"
    )
    loc_dir = tmp_path / "common" / "scripted_localisation"
    loc_dir.mkdir(parents=True)
    (loc_dir / "icons.txt").write_text("localization_key = GFX_bare_icon\n")

    validator = V.Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_gfx_icons()

    assert validator._issues == []


def test_digit_prefixed_defined_loc_is_tracked_via_gui(tmp_path):
    gui_dir = tmp_path / "interface"
    gui_dir.mkdir()
    gui = gui_dir / "consumer.gui"
    gui.write_text('image = "[991_maoist_influence]"\n')

    used, paths = V.process_file_for_used_localisations(
        (str(gui), {"991_maoist_influence"}, False, str(tmp_path))
    )
    assert used == ["991_maoist_influence"]
    assert paths == {"991_maoist_influence": "consumer.gui"}
    assert _scan_loc_tokens("[991_maoist_influence]", False) == {"991_maoist_influence"}


def test_defined_bracketed_invocation_is_tracked(tmp_path):
    path = tmp_path / "consumer.txt"
    path.write_text("custom_effect_tooltip = [DefinedNestedLoc]\n")

    used, paths = V.process_file_for_used_localisations(
        (str(path), {"DefinedNestedLoc"}, False, str(tmp_path))
    )
    assert used == ["DefinedNestedLoc"]
    assert paths == {"DefinedNestedLoc": "consumer.txt"}


def test_english_yml_keeps_undefined_bracketed_invocation(tmp_path):
    path = tmp_path / "localisation" / "english" / "consumer_l_english.yml"
    path.parent.mkdir(parents=True)
    path.write_text('l_english:\n  text: "[MissingYmlLoc] [GetYear]"\n')
    translated = tmp_path / "localisation" / "braz_por" / path.name
    translated.parent.mkdir(parents=True)
    translated.write_text('l_braz_por:\n  text: "[MissingYmlLoc]"\n')

    used, paths = V.process_file_for_used_localisations(
        (str(path), set(), False, str(tmp_path))
    )
    assert used == ["MissingYmlLoc"]
    assert paths == {"MissingYmlLoc": "consumer_l_english.yml"}

    validator = V.Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_missing_scripted_localisations([], [], used, paths)
    assert validator._issues[0].file == "localisation/english/consumer_l_english.yml"


def test_gui_keeps_undefined_bracketed_invocation(tmp_path):
    path = tmp_path / "consumer.gui"
    path.write_text('text = "[MissingGuiLoc]"\n')

    used, paths = V.process_file_for_used_localisations(
        (str(path), set(), False, str(tmp_path))
    )
    assert used == ["MissingGuiLoc"]
    assert paths == {"MissingGuiLoc": "consumer.gui"}


def test_scoped_bracketed_invocation_tracks_member_name():
    assert _scan_loc_tokens("[THIS.example_scripted_loc]", False) == {
        "example_scripted_loc"
    }


def test_multi_scope_bracketed_invocation_tracks_member_name():
    # A map-mode tooltip scopes to a state, so the country scripted loc is only reachable
    # as [FROM.CONTROLLER.name]; a single-segment scope class reported it as unused.
    assert _scan_loc_tokens("[FROM.CONTROLLER.map_mode_ruling_party]", False) == {
        "map_mode_ruling_party"
    }


def test_unknown_lowercase_and_uppercase_bracket_calls_are_retained():
    assert _scan_loc_tokens("[status] [USA_STATUS]", False) == {
        "status",
        "USA_STATUS",
    }


def test_engine_getters_are_not_scripted_loc_candidates(tmp_path):
    getters = " ".join(
        f"[{value}] [ROOT.{value}] [FROM.CONTROLLER.{value}]"
        for value in (
            "GetFullName",
            "GetRank",
            "GetRulingParty",
            "GetCountryContinent",
        )
    )
    gui = tmp_path / "consumer.gui"
    gui.write_text(f'text = "{getters} [MissingGuiLoc]"\n')
    yml = tmp_path / "localisation" / "english" / "consumer_l_english.yml"
    yml.parent.mkdir(parents=True)
    yml.write_text(f'l_english:\n  text: "{getters} [MissingYmlLoc]"\n')

    gui_used, _ = V.process_file_for_used_localisations(
        (str(gui), set(), False, str(tmp_path))
    )
    yml_used, _ = V.process_file_for_used_localisations(
        (str(yml), set(), False, str(tmp_path))
    )

    assert gui_used == ["MissingGuiLoc"]
    assert yml_used == ["MissingYmlLoc"]


def test_defined_get_prefixed_scripted_loc_is_retained():
    assert _scan_loc_tokens("[GetProjectStatus]", False, {"GetProjectStatus"}) == {
        "GetProjectStatus"
    }


def test_staged_gui_uses_full_definition_set(tmp_path):
    loc_dir = tmp_path / "common" / "scripted_localisation"
    loc_dir.mkdir(parents=True)
    (loc_dir / "definitions.txt").write_text(
        "defined_text = { name = ExistingGuiLoc text = { localization_key = KEY } }\n"
    )
    gui_dir = tmp_path / "interface"
    gui_dir.mkdir()
    gui = gui_dir / "consumer.gui"
    gui.write_text('text = "[ExistingGuiLoc] [MissingGuiLoc]"\n')

    validator = V.Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.staged_only = True
    validator.staged_files = [str(gui)]
    validator.run_validations()

    missing = [
        issue.message
        for issue in validator._issues
        if issue.category == "missing-scripted-loc"
    ]
    assert len(missing) == 1
    assert "missingguiloc" in missing[0].lower()


def test_builtin_and_ordinary_syntax_do_not_create_candidates():
    text = (
        "localization_key = ORDINARY_LOC_KEY\n"
        "text = [GetDateText]\n"
        "text = [ROOT.GetName]\n"
        "text = [?country_var]\n"
        "text = $ORDINARY_LOC_KEY$\n"
    )
    assert _scan_loc_tokens(text, is_scripted_loc_file=True) == set()


def test_hyphenated_scripted_loc_is_defined_and_used():
    # Sub-ideology names can carry hyphens (e.g. `Test-State_valid`); a name class
    # without `-` truncates them to `Test` on both sides and invents unused findings.
    defined, _ = V._scan_defined_locs(
        "defined_text = { name = Test-State_valid }", "ideologies.txt"
    )
    assert defined == ["Test-State_valid"]
    assert _scan_loc_tokens("[Test-State_valid]", False) == {"Test-State_valid"}


def test_reference_line_skips_substring_match(tmp_path):
    path = tmp_path / "loc_l_english.yml"
    path.write_text(
        'l_english:\n a: "[SAF.GetAdjective]"\n b: "filler"\n c: "[SAF.Adjective]"\n'
    )
    assert V._find_reference_line(str(path), "adjective") == 4


def test_definition_line_skips_longer_name_prefix(tmp_path):
    path = tmp_path / "defs.txt"
    path.write_text(
        "defined_text = {\n\tname = Test-State_valid\n}\n"
        "defined_text = {\n\tname = communist\n}\n"
    )
    assert V._find_definition_line(str(path), "communist") == 5


def _write_sloc(tmp_path, name, body):
    loc_dir = tmp_path / "common" / "scripted_localisation"
    loc_dir.mkdir(parents=True, exist_ok=True)
    path = loc_dir / name
    path.write_text(body, encoding="utf-8")
    return str(path)


def test_defined_scan_reports_names_and_their_file(tmp_path):
    path = _write_sloc(
        tmp_path,
        "defs.txt",
        "defined_text = {\n\tname = FirstLoc\n}\n"
        "defined_text = {\n\tname = SecondLoc\n}\n",
    )
    names, paths = V.process_file_for_defined_localisations(
        (path, False, str(tmp_path))
    )
    assert names == ["FirstLoc", "SecondLoc"]
    assert paths == {"FirstLoc": "defs.txt", "SecondLoc": "defs.txt"}


def test_defined_scan_ignores_a_file_without_defined_text(tmp_path):
    path = _write_sloc(tmp_path, "notes.txt", "name = NotADefinedText\n")
    assert V.process_file_for_defined_localisations((path, False, str(tmp_path))) == (
        [],
        {},
    )


def test_defined_scan_skips_the_french_loc_dump(tmp_path):
    # 00_scripted_localisation_FR_loc.txt is a translation dump, not definitions
    # (AGENTS.md keeps non-English loc out of scope).
    path = _write_sloc(
        tmp_path,
        "00_scripted_localisation_FR_loc.txt",
        "defined_text = {\n\tname = FrenchOnly\n}\n",
    )
    assert V.process_file_for_defined_localisations((path, False, str(tmp_path))) == (
        [],
        {},
    )


def test_scans_skip_ignored_directories(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    path = docs / "sample.txt"
    path.write_text("defined_text = {\n\tname = DocsOnly\n}\n", encoding="utf-8")

    assert (
        V.process_file_for_defined_localisations((str(path), False, str(tmp_path)))[0]
        == []
    )
    assert V.process_file_for_used_localisations(
        (str(path), {"DocsOnly"}, False, str(tmp_path))
    ) == ([], {})


def test_usage_scan_returns_nothing_when_no_name_matches(tmp_path):
    path = tmp_path / "consumer.txt"
    path.write_text("custom_effect_tooltip = SomeOtherKey\n")
    assert V.process_file_for_used_localisations(
        (str(path), {"DefinedLoc"}, False, str(tmp_path))
    ) == ([], {})


def test_reference_line_falls_back_through_the_tooltip_syntax(tmp_path):
    path = tmp_path / "consumer.txt"
    path.write_text(
        "filler = yes\ncustom_effect_tooltip = MyScriptedLoc\n",
    )
    assert V._find_reference_line(str(path), "myscriptedloc") == 2


def test_reference_line_skips_an_earlier_tooltip_for_another_key(tmp_path):
    path = tmp_path / "consumer.txt"
    path.write_text(
        "custom_effect_tooltip = OtherLoc\ncustom_trigger_tooltip = MyScriptedLoc\n",
    )
    assert V._find_reference_line(str(path), "myscriptedloc") == 2


def test_reference_line_falls_back_to_a_plain_search(tmp_path):
    path = tmp_path / "consumer.txt"
    path.write_text("filler = yes\nsomething = MyScriptedLoc\n")
    assert V._find_reference_line(str(path), "myscriptedloc") == 2


def test_reference_line_of_an_unreadable_file_is_zero(tmp_path):
    assert V._find_reference_line(str(tmp_path / "absent.txt"), "anything") == 0


def test_definition_line_falls_back_to_a_plain_search(tmp_path):
    # The anchored pattern refuses `name = communist_party` for `communist`;
    # the substring fallback still points at the only plausible line.
    path = tmp_path / "defs.txt"
    path.write_text("filler = yes\nname = communist_party\n")
    assert V._find_definition_line(str(path), "communist") == 2


def test_definition_line_of_an_unreadable_file_is_zero(tmp_path):
    assert V._find_definition_line(str(tmp_path / "absent.txt"), "anything") == 0


def test_meta_effect_template_counts_as_a_use(tmp_path):
    _write_sloc(
        tmp_path,
        "defs.txt",
        "defined_text = {\n\tname = tooltip_EU_FRA_approve\n}\n",
    )
    consumer = tmp_path / "common" / "scripted_effects" / "meta.txt"
    consumer.parent.mkdir(parents=True)
    consumer.write_text(
        "meta_effect = {\n"
        "\ttext = { custom_effect_tooltip = tooltip_EU_[TAG]_approve }\n"
        "}\n",
        encoding="utf-8",
    )

    used, paths = V.ScriptedLocalisation.get_all_used_localisations(
        str(tmp_path),
        {"tooltip_EU_FRA_approve"},
        lowercase=False,
        return_paths=True,
        workers=1,
    )

    assert "tooltip_EU_FRA_approve" in used
    assert paths["tooltip_EU_FRA_approve"] == "<meta_effect>"


def test_unused_definition_is_reported_with_its_line(tmp_path):
    _write_sloc(
        tmp_path,
        "defs.txt",
        "defined_text = {\n\tname = UsedLoc\n}\n"
        "defined_text = {\n\tname = OrphanLoc\n}\n",
    )
    validator = V.Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_unused_scripted_localisations(
        [],
        ["UsedLoc", "OrphanLoc"],
        {"UsedLoc": "defs.txt", "OrphanLoc": "defs.txt"},
        ["UsedLoc"],
    )

    assert len(validator._issues) == 1
    issue = validator._issues[0]
    assert issue.category == "unused-scripted-loc"
    assert "orphanloc" in issue.message.lower()
    assert issue.file == "common/scripted_localisation/defs.txt"
    assert issue.line == 5


def test_unused_definition_whose_file_is_gone_is_not_reported(tmp_path):
    validator = V.Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_unused_scripted_localisations(
        [], ["OrphanLoc"], {"OrphanLoc": "deleted.txt"}, []
    )
    assert validator._issues == []


def test_unused_check_skips_the_preemptive_party_slot_library(tmp_path):
    _write_sloc(
        tmp_path,
        "defs.txt",
        "defined_text = {\n\tname = eu_parl_pg_party_7\n}\n",
    )
    validator = V.Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_unused_scripted_localisations(
        [], ["eu_parl_pg_party_7"], {"eu_parl_pg_party_7": "defs.txt"}, []
    )
    assert validator._issues == []


def test_missing_check_ignores_a_reference_it_cannot_locate(tmp_path):
    validator = V.Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_missing_scripted_localisations(
        [], [], ["GhostLoc"], {"GhostLoc": "no_such_file.txt"}
    )
    assert validator._issues == []


def test_gfx_icon_check_flags_an_undefined_sprite(tmp_path):
    interface = tmp_path / "interface"
    interface.mkdir()
    (interface / "icons.gfx").write_text(
        "spriteTypes = {\n\tspriteType = { name = GFX_real_icon }\n}\n"
    )
    _write_sloc(
        tmp_path,
        "icons.txt",
        "defined_text = {\n"
        "\tname = Icon\n"
        "\ttext = { localization_key = GFX_real_icon }\n"
        "\ttext = { localization_key = GFX_absent_icon }\n"
        "}\n",
    )

    validator = V.Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_gfx_icons()

    assert len(validator._issues) == 1
    assert validator._issues[0].category == "gfx-icon"
    assert "GFX_absent_icon" in validator._issues[0].message
    assert validator._issues[0].line == 4


def test_gfx_icon_check_accepts_a_vanilla_sprite(tmp_path, monkeypatch):
    monkeypatch.setattr(
        V, "_load_vanilla_sprite_manifest", lambda: frozenset({"GFX_vanilla_icon"})
    )
    interface = tmp_path / "interface"
    interface.mkdir()
    (interface / "icons.gfx").write_text("spriteTypes = {\n}\n")
    _write_sloc(tmp_path, "icons.txt", "localization_key = GFX_vanilla_icon\n")

    validator = V.Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_gfx_icons()

    assert validator._issues == []


def test_gfx_icon_check_in_staged_mode_reads_only_staged_files(tmp_path):
    interface = tmp_path / "interface"
    interface.mkdir()
    (interface / "icons.gfx").write_text("spriteTypes = {\n}\n")
    staged = _write_sloc(
        tmp_path, "staged.txt", "localization_key = GFX_staged_missing\n"
    )
    _write_sloc(tmp_path, "other.txt", "localization_key = GFX_other_missing\n")

    validator = V.Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.staged_files = [staged]
    validator.validate_gfx_icons()

    messages = [issue.message for issue in validator._issues]
    assert any("GFX_staged_missing" in m for m in messages)
    assert not any("GFX_other_missing" in m for m in messages)


def _run_rows(tmp_path):
    validator = V.Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.run_validations()
    return [
        (issue.category, issue.message, issue.file, issue.line)
        for issue in validator._issues
    ]


def test_one_worker_run_scans_in_process(tmp_path, monkeypatch):
    _write_sloc(
        tmp_path,
        "defs.txt",
        "defined_text = {\n\tname = UsedLoc\n}\n"
        "defined_text = {\n\tname = OrphanLoc\n}\n",
    )
    gui = tmp_path / "interface" / "use.gui"
    gui.parent.mkdir()
    gui.write_text('text = "[UsedLoc]"\ntext = "[GhostLoc]"\n', encoding="utf-8")

    def no_pool(*_args, **_kwargs):
        raise AssertionError("one worker must not start a pool")

    monkeypatch.setenv("MD_MAX_WORKERS", "1")
    monkeypatch.setattr(V, "Pool", no_pool)
    assert V.ScriptedLocalisation.get_all_defined_localisations(str(tmp_path)) == [
        "usedloc",
        "orphanloc",
    ]

    assert _run_rows(tmp_path) == [
        ("missing-scripted-loc", "ghostloc", "interface/use.gui", 2),
        (
            "unused-scripted-loc",
            "orphanloc",
            "common/scripted_localisation/defs.txt",
            5,
        ),
    ]


class _InlinePool:
    """Stand-in for the validator's shared worker pool: maps in-process."""

    def __init__(self):
        self.closed = False

    def map(self, fn, items, chunksize=None):
        return [fn(item) for item in items]

    def close(self):
        self.closed = True

    def join(self):
        pass


def test_supplied_pool_is_reused_and_left_open(tmp_path):
    _write_sloc(tmp_path, "defs.txt", "defined_text = {\n\tname = SharedLoc\n}\n")
    for name in ("a.txt", "b.txt"):
        consumer = tmp_path / name
        consumer.write_text("custom_effect_tooltip = SharedLoc\n", encoding="utf-8")

    pool = _InlinePool()
    defined = V.ScriptedLocalisation.get_all_defined_localisations(
        str(tmp_path), lowercase=False, pool=pool
    )
    used, paths = V.ScriptedLocalisation.get_all_used_localisations(
        str(tmp_path),
        set(defined),
        lowercase=False,
        return_paths=True,
        pool=pool,
    )

    assert defined == ["SharedLoc"]
    # Recorded once, from whichever consumer was scanned first.
    assert used == ["SharedLoc"]
    assert paths["SharedLoc"] in {"a.txt", "b.txt"}
    assert pool.closed is False


def test_full_run_reports_unused_definitions_and_undefined_icons(tmp_path):
    interface = tmp_path / "interface"
    interface.mkdir()
    (interface / "icons.gfx").write_text("spriteTypes = {\n}\n")
    _write_sloc(
        tmp_path,
        "defs.txt",
        "defined_text = {\n"
        "\tname = OrphanLoc\n"
        "\ttext = { localization_key = GFX_absent_icon }\n"
        "}\n",
    )

    validator = V.Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.run_validations()

    categories = {issue.category for issue in validator._issues}
    assert "unused-scripted-loc" in categories
    assert "gfx-icon" in categories


def test_staged_run_without_staged_files_does_nothing(tmp_path):
    _write_sloc(tmp_path, "defs.txt", "defined_text = {\n\tname = OrphanLoc\n}\n")
    validator = V.Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.staged_only = True
    validator.staged_files = []
    validator.run_validations()
    assert validator._issues == []


def test_usage_scan_ignores_non_english_localisation(tmp_path):
    english = tmp_path / "localisation" / "english"
    french = tmp_path / "localisation" / "french"
    english.mkdir(parents=True)
    french.mkdir(parents=True)
    (english / "consumer_l_english.yml").write_text(
        'l_english:\n key: "[EnglishOnly]"\n', encoding="utf-8-sig"
    )
    (french / "consumer_l_french.yml").write_text(
        'l_french:\n key: "[FrenchOnly]"\n', encoding="utf-8-sig"
    )

    used = V.ScriptedLocalisation.get_all_used_localisations(
        str(tmp_path), {"EnglishOnly", "FrenchOnly"}, workers=1
    )

    assert "englishonly" in used
    assert "frenchonly" not in used


def test_missing_references_in_one_file_are_reported_in_name_order(tmp_path):
    names = [f"gone_{letter}" for letter in "jihgfedcba"]
    gui = tmp_path / "interface" / "use.gui"
    gui.parent.mkdir()
    gui.write_text("".join(f'text = "[{name}]"\n' for name in names), encoding="utf-8")

    assert _run_rows(tmp_path) == [
        ("missing-scripted-loc", name, "interface/use.gui", names.index(name) + 1)
        for name in sorted(names)
    ]


DOCUMENTED = frozenset({"GetName", "GetNameWithFlag", "GetAdjective", "Owner"})


def test_getter_spelling_accepts_documented_and_defined_members():
    for member in ("GetName", "GetNameWithFlag", "Owner", "GetCountryContinent"):
        assert V._getter_spelling_message(member, set(), DOCUMENTED) == ""
    assert (
        V._getter_spelling_message("GetProjectStatus", {"getprojectstatus"}, DOCUMENTED)
        == ""
    )


def test_getter_spelling_names_the_documented_spelling():
    assert V._getter_spelling_message("Getname", set(), DOCUMENTED) == (
        "'Getname' is not the documented getter spelling 'GetName'"
    )
    assert "'GetNameWithFlag'" in V._getter_spelling_message(
        "GetNamewithFlag", set(), DOCUMENTED
    )
    assert "'Owner'" in V._getter_spelling_message("OWNER", set(), DOCUMENTED)


def test_getter_spelling_reports_unknown_get_members_only():
    assert "neither a defined scripted localisation" in V._getter_spelling_message(
        "GetAdj", set(), DOCUMENTED
    )
    # Undefined non-get members belong to the missing-scripted-loc check.
    assert V._getter_spelling_message("MissingLoc", set(), DOCUMENTED) == ""


def test_documented_getters_read_the_vanilla_reference(tmp_path):
    assert V._documented_getters(str(tmp_path)) == frozenset()
    doc = tmp_path / V._LOC_OBJECTS_DOC
    doc.parent.mkdir(parents=True)
    doc.write_text(
        "## Country\n\n### Properties\n**GetName**\n\nGets the name.\n",
        encoding="utf-8",
    )
    assert V._documented_getters(str(tmp_path)) == frozenset({"GetName"})


def test_documented_getters_cover_the_repository_reference():
    repo = Path(__file__).resolve().parents[3]
    documented = V._documented_getters(str(repo))
    assert {"GetName", "GetNameWithFlag", "GetFlag", "GetCallsign"} <= documented


def test_getter_refs_report_member_and_line(tmp_path):
    path = tmp_path / "consumer_l_english.yml"
    path.write_text(
        'l_english:\n key: "[ROOT.GetName] [?var|0]"\n # [FROM.Getname]\n'
        ' other: "[FROM.CONTROLLER.Getname]"\n',
        encoding="utf-8-sig",
    )
    assert V.process_file_for_getter_refs(str(path)) == [
        ("GetName", 2),
        ("Getname", 4),
    ]


def _getter_mod(tmp_path):
    english = tmp_path / "localisation" / "english"
    english.mkdir(parents=True)
    (english / "a_l_english.yml").write_text(
        'l_english:\n key: "[ROOT.GetName] [THIS.Getname] [ROOT.GetDefinedLoc]"\n',
        encoding="utf-8-sig",
    )
    interface = tmp_path / "interface"
    interface.mkdir()
    (interface / "a.gui").write_text('text = "[GetAdj]"\n')
    return tmp_path


def test_getter_spelling_check_warns_per_call(tmp_path):
    mod = _getter_mod(tmp_path)
    doc = mod / V._LOC_OBJECTS_DOC
    doc.parent.mkdir(parents=True)
    doc.write_text("**GetName**\n", encoding="utf-8")

    validator = V.Validator(mod_path=str(mod), use_colors=False, workers=1)
    validator.validate_getter_spelling(["GetDefinedLoc"])

    found = {
        (issue.file.replace("\\", "/"), issue.line, issue.severity, issue.category)
        for issue in validator._issues
    }
    assert found == {
        ("localisation/english/a_l_english.yml", 2, "warning", "loc-getter-spelling"),
        ("interface/a.gui", 1, "warning", "loc-getter-spelling"),
    }


def test_getter_spelling_check_skips_without_the_reference(tmp_path):
    validator = V.Validator(
        mod_path=str(_getter_mod(tmp_path)), use_colors=False, workers=1
    )
    validator.validate_getter_spelling([])
    assert validator._issues == []


def _run_getter_check(tmp_path, monkeypatch, workers=1):
    """Full run whose getter check must take every call from the usage scan."""
    validator = V.Validator(mod_path=str(tmp_path), use_colors=False, workers=workers)
    pool_map = validator._pool_map

    def no_second_read(func, args_list, *args, **kwargs):
        assert not (func is V.process_file_for_getter_refs and args_list)
        return pool_map(func, args_list, *args, **kwargs)

    monkeypatch.setattr(validator, "_pool_map", no_second_read)
    validator.run_all_validations()
    return [
        (issue.message, issue.file.replace("\\", "/"), issue.line)
        for issue in validator._issues
        if issue.category == "loc-getter-spelling"
    ]


def test_getter_check_reads_first_last_and_crlf_lines_from_the_usage_scan(
    tmp_path, monkeypatch
):
    write_under(tmp_path, V._LOC_OBJECTS_DOC, "**GetName**\n\n**GetFlag**\n")
    write_under(
        tmp_path,
        "interface/edges.gui",
        '[ROOT.Getname]\ntext = "x"\ntext = "[GetFlags]"',
    )
    write_under(
        tmp_path,
        "localisation/english/crlf_l_english.yml",
        'l_english:\r\n a:0 "[ROOT.GetName]"\r\n'
        ' b:0 "[FROM.GETFLAG] [Root.GetName]"\r\n c:0 "[THIS.Getflag]"',
    )

    assert _run_getter_check(tmp_path, monkeypatch) == [
        (
            "'GETFLAG' is not the documented getter spelling 'GetFlag'",
            "localisation/english/crlf_l_english.yml",
            3,
        ),
        (
            "'Getflag' is not the documented getter spelling 'GetFlag'",
            "localisation/english/crlf_l_english.yml",
            4,
        ),
        (
            "'Getname' is not the documented getter spelling 'GetName'",
            "interface/edges.gui",
            1,
        ),
        (
            "'GetFlags' is neither a defined scripted localisation "
            "nor a documented engine getter",
            "interface/edges.gui",
            3,
        ),
    ]


def test_pooled_getter_check_matches_the_in_process_run(
    tmp_path, monkeypatch, pool_sizes
):
    monkeypatch.setenv("MD_MAX_WORKERS", "2")
    write_under(tmp_path, V._LOC_OBJECTS_DOC, "**GetName**\n")
    for index in range(12):
        write_under(
            tmp_path,
            f"interface/g{index:02}.gui",
            "\n" * index + f'text = "[ROOT.Getname{index}] [ROOT.GETNAME]"\n',
        )

    pooled = _run_getter_check(tmp_path, monkeypatch, workers=2)

    assert pool_sizes and set(pool_sizes) == {2}
    assert pooled == _run_getter_check(tmp_path, monkeypatch)
    # Files come back in directory order, so compare the rows as a set.
    assert sorted(pooled) == sorted(
        row
        for index in range(12)
        for row in (
            (
                f"'Getname{index}' is neither a defined scripted localisation "
                "nor a documented engine getter",
                f"interface/g{index:02}.gui",
                index + 1,
            ),
            (
                "'GETNAME' is not the documented getter spelling 'GetName'",
                f"interface/g{index:02}.gui",
                index + 1,
            ),
        )
    )
