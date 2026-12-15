"""Unit tests for validate_file_paths — cross-platform path hazards."""

import pytest
import validate_file_paths as vfp

_MANIFEST_SAMPLE = """
directory
name = common
sub_directories = yes
file_extension = .txt

directory
name = map
sub_directories = no
file_extension = .bmp
"""

_DESCRIPTOR = """version="2.0.0"
replace_path = "common/ai_focuses"
replace_path = "history/countries/"
replace_path = "history/countries"
"""


def _validator(tmp_path, tracked, vanilla, monkeypatch, descriptor=_DESCRIPTOR):
    (tmp_path / "descriptor.mod").write_text(descriptor, encoding="utf-8")
    monkeypatch.setattr(vfp, "tracked_content_paths", lambda _p: tracked)
    monkeypatch.setattr(vfp, "find_hoi4_install", lambda: None)
    monkeypatch.setattr(vfp, "load_paths_manifest", lambda: set(vanilla))
    validator = vfp.Validator(mod_path=str(tmp_path), use_colors=False)
    validator.run_validations()
    return validator


def test_parse_checksum_manifest_reads_directory_blocks():
    assert vfp.parse_checksum_manifest(_MANIFEST_SAMPLE) == [
        ("common", ".txt", True),
        ("map", ".bmp", False),
    ]


def test_parse_checksum_manifest_ignores_extension_without_directory():
    assert vfp.parse_checksum_manifest("file_extension = .txt\n") == []


def test_replaced_dirs_normalises_trailing_slash(tmp_path):
    (tmp_path / "descriptor.mod").write_text(_DESCRIPTOR, encoding="utf-8")
    assert vfp.replaced_dirs(str(tmp_path)) == {
        "common/ai_focuses",
        "history/countries",
    }


def test_replaced_dirs_without_descriptor(tmp_path):
    assert vfp.replaced_dirs(str(tmp_path)) == set()


def test_case_collision_groups_pairs_only_case_variants():
    groups = vfp.case_collision_groups(
        ["common/a/Foo.txt", "common/a/foo.txt", "common/a/bar.txt"]
    )
    assert groups == [["common/a/Foo.txt", "common/a/foo.txt"]]


def test_case_collision_groups_ignores_unique_paths():
    assert vfp.case_collision_groups(["common/a.txt", "common/b.txt"]) == []


@pytest.mark.parametrize(
    "path",
    [
        "common/units/names.txt",
        "history/countries/TUR - Turkey.txt",
        "gfx/leaders/GER/Rüdiger_Drews.dds",
    ],
)
def test_windows_name_problem_accepts_shipped_names(path):
    assert vfp.windows_name_problem(path) is None


@pytest.mark.parametrize(
    "path",
    [
        "common/ideas/what?.txt",
        "common/ideas/a<b>.txt",
        "common/trailing /file.txt",
        "common/ideas/trailing.",
        "common/NUL/file.txt",
        "common/ideas/aux.txt",
    ],
)
def test_windows_name_problem_rejects_hostile_names(path):
    assert vfp.windows_name_problem(path) is not None


@pytest.mark.parametrize(
    "path",
    [
        "gfx/interface/decisions/decision_olympics.png",
        "gfx/leaders/PER/small/Portrait_Hossein_Khanzadi_small.jpg",
        "gfx/event_pictures/generic/events/trade_agreement.jpeg",
        "gfx/leaders/POL/rudiger.psd",
        "gfx/interface/equipmentdesigner/planes/plane_designer_popup_bg.xcf",
        "gfx/interface/ideas/china/CHI_taiwanese_collaboration.tiff",
        "gfx/interface/decisions/SHOUTING.PNG",
    ],
)
def test_source_art_problem_rejects_source_formats(path):
    assert vfp.source_art_problem(path) is not None


@pytest.mark.parametrize(
    "path",
    [
        "gfx/leaders/GER/Rüdiger_Drews.dds",
        "gfx/flags/GER.tga",
        # map/ ships its terrain data as BMP because the engine requires it there.
        "map/provinces.bmp",
        # A .dds whose stem merely ends in a source-format name is not source art.
        "gfx/interface/goals/united_kingdom/Cambridge.png2.dds",
    ],
)
def test_source_art_problem_accepts_shipped_formats(path):
    assert vfp.source_art_problem(path) is None


def test_source_art_is_an_error(tmp_path, monkeypatch):
    validator = _validator(
        tmp_path,
        ["gfx/interface/decisions/decision_olympics.png"],
        ["common/dynamic_modifiers/wuw_dynamic_modifiers.txt"],
        monkeypatch,
    )
    assert validator.errors_found == 1
    assert validator.warnings_found == 0
    assert validator._issues[0].category == "source-art-format"


def test_scripted_localisation_prefix_check_is_scoped_and_advisory(
    tmp_path, monkeypatch
):
    validator = _validator(
        tmp_path,
        [
            "common/scripted_localisation/00_generic.txt",
            "common/scripted_localisation/99_USA_scripted_localisation.txt",
            "common/scripted_localisation/02_system.txt",
            "common/scripted_localisation/SAU_scripted_localisation.txt",
            "common/scripted_localisation/١٢_unicode_digits.txt",
            "common/scripted_localisation/nested/unprefixed.txt",
            "common/scripted_localisation/README.md",
            "common/ideas/unprefixed.txt",
        ],
        ["common/dynamic_modifiers/wuw_dynamic_modifiers.txt"],
        monkeypatch,
    )
    assert [(i.severity, i.category, i.file) for i in validator._issues] == [
        (
            "warning",
            "scripted-loc-file-prefix",
            "common/scripted_localisation/SAU_scripted_localisation.txt",
        ),
        (
            "warning",
            "scripted-loc-file-prefix",
            "common/scripted_localisation/١٢_unicode_digits.txt",
        ),
    ]


def test_source_art_check_is_scoped_to_gfx(tmp_path, monkeypatch):
    # map/ ships a PNG modding guide that is not a texture.
    validator = _validator(
        tmp_path,
        ["map/zz_terrain_use_guide.png", "gfx/interface/a.png"],
        ["common/dynamic_modifiers/wuw_dynamic_modifiers.txt"],
        monkeypatch,
    )
    assert [i.file for i in validator._issues] == ["gfx/interface/a.png"]


def test_working_file_message_differs_from_uncompressed():
    # The two classes stay distinguishable so either can be graded on its own.
    assert "cannot load" in vfp.source_art_problem("gfx/leaders/POL/rudiger.psd")
    assert "mipmaps" in vfp.source_art_problem("gfx/interface/a.png")


def test_vanilla_case_collision_is_an_error(tmp_path, monkeypatch):
    validator = _validator(
        tmp_path,
        ["common/dynamic_modifiers/WUW_dynamic_modifiers.txt"],
        ["common/dynamic_modifiers/wuw_dynamic_modifiers.txt"],
        monkeypatch,
    )
    assert validator.errors_found == 1
    assert validator._issues[0].category == "vanilla-path-case"


def test_exact_vanilla_override_is_clean(tmp_path, monkeypatch):
    validator = _validator(
        tmp_path,
        ["common/dynamic_modifiers/wuw_dynamic_modifiers.txt"],
        ["common/dynamic_modifiers/wuw_dynamic_modifiers.txt"],
        monkeypatch,
    )
    assert validator.errors_found == 0
    assert validator.warnings_found == 0


def test_case_collision_in_replaced_dir_is_a_warning(tmp_path, monkeypatch):
    validator = _validator(
        tmp_path,
        ["common/ai_focuses/usa.txt"],
        ["common/ai_focuses/USA.txt"],
        monkeypatch,
    )
    assert validator.errors_found == 0
    assert validator.warnings_found == 1


def test_directory_case_collision_is_an_error(tmp_path, monkeypatch):
    validator = _validator(
        tmp_path,
        ["common/Dynamic_modifiers/99_AFG.txt"],
        ["common/dynamic_modifiers/wuw_dynamic_modifiers.txt"],
        monkeypatch,
    )
    assert validator.errors_found == 1
    assert "directory differs only in case" in validator._issues[0].message


@pytest.mark.parametrize(
    "paths, expected",
    [
        (
            ["gfx/ideas/example/Foo.dds", "gfx/ideas/example/foo.dds"],
            ("gfx/ideas/example/Foo.dds", "tracked paths"),
        ),
        (
            ["gfx/ideas/Example/air/a.dds", "gfx/ideas/example/army/b.dds"],
            ("gfx/ideas/Example", "tracked directories"),
        ),
        (
            ["gfx/ideas/example/air/a.dds", "gfx/ideas/example/army/b.dds"],
            None,
        ),
    ],
)
def test_internal_case_collisions(tmp_path, monkeypatch, paths, expected):
    validator = _validator(
        tmp_path,
        paths,
        ["common/dynamic_modifiers/wuw_dynamic_modifiers.txt"],
        monkeypatch,
    )
    issues = [i for i in validator._issues if i.category == "internal-path-case"]
    if expected is None:
        assert validator.errors_found == 0
        assert not issues
    else:
        filepath, message_prefix = expected
        assert validator.errors_found == 1
        assert len(issues) == 1
        assert issues[0].file == filepath
        assert issues[0].message.startswith(message_prefix)


def test_missing_descriptor_fails_setup(tmp_path, monkeypatch):
    monkeypatch.setattr(vfp, "tracked_content_paths", lambda _p: ["common/a.txt"])
    validator = vfp.Validator(mod_path=str(tmp_path), use_colors=False)
    validator.run_validations()
    assert validator.errors_found == 1
    assert validator._issues[0].category == "paths-setup"


def test_missing_vanilla_list_fails_setup(tmp_path, monkeypatch):
    (tmp_path / "descriptor.mod").write_text(_DESCRIPTOR, encoding="utf-8")
    monkeypatch.setattr(vfp, "tracked_content_paths", lambda _p: ["common/a.txt"])
    monkeypatch.setattr(vfp, "find_hoi4_install", lambda: None)
    monkeypatch.setattr(vfp, "load_paths_manifest", set)
    validator = vfp.Validator(mod_path=str(tmp_path), use_colors=False)
    validator.run_validations()
    assert validator.errors_found == 1
    assert validator._issues[0].category == "paths-setup"


def test_shipped_manifest_covers_the_checksummed_roots():
    paths = vfp.load_paths_manifest()
    assert len(paths) > 4000
    assert {p.split("/", 1)[0] for p in paths} == {
        "common",
        "events",
        "history",
        "map",
    }
