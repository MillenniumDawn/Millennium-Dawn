"""Scanning and reporting tests for validate_unused_textures.

The unused/missing verdict is the union of five independent scans (.gfx blocks,
game-script .txt, .mesh blobs, loc text icons, vanilla). Each is exercised on
its own here, because a scan that silently returns nothing turns live art into
an "unused" finding and a dead reference into silence.
"""

import argparse
import os

import pytest
import validate_unused_textures as vut
from shared.suite import run_validator
from validate_unused_textures import Validator


def _write(path, body="", binary=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if binary is None:
        path.write_text(body, encoding="utf-8")
    else:
        path.write_bytes(binary)
    return str(path)


def _write_sprite(tmp_path, texture, quoted=True, write_texture=True):
    if write_texture:
        _write(tmp_path / texture)
    tex = f'"{texture}"' if quoted else texture
    _write(
        tmp_path / "interface" / "icons.gfx",
        f'spriteType = {{\n\tname = "GFX_x"\n\ttexturefile = {tex}\n}}\n',
    )


# --- texture discovery ------------------------------------------------------


def test_texture_discovery_skips_flags_and_unshipped_dumps(tmp_path):
    _write(tmp_path / "gfx" / "interface" / "kept.dds")
    _write(tmp_path / "gfx" / "flags" / "USA.tga")
    _write(tmp_path / "gfx" / "resources" / "dump.dds")
    _write(tmp_path / "gfx" / "loadingscreens" / "splash.png")
    _write(tmp_path / "gfx" / "interface" / "notes.md")

    assert vut.find_texture_files(str(tmp_path)) == {"gfx/interface/kept.dds"}


def test_gfx_file_discovery_skips_the_same_dumps(tmp_path):
    _write(tmp_path / "interface" / "real.gfx", "spriteTypes = {\n}\n")
    _write(tmp_path / "gfx" / "loadingscreens" / "dump.gfx", "spriteTypes = {\n}\n")

    validator = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    found = validator._find_all_gfx_files()

    assert [os.path.basename(f) for f in found] == ["real.gfx"]


@pytest.mark.parametrize("folder", vut.EXTRA_SKIP_PATTERNS)
def test_checkout_folder_named_for_a_dump_is_still_scanned(tmp_path, folder):
    root = tmp_path / folder
    _write(root / "gfx" / "interface" / "kept.dds")
    gfx = _write(root / "interface" / "real.gfx", "spriteTypes = {\n}\n")

    validator = Validator(mod_path=str(root), use_colors=False, workers=1)

    assert vut.find_texture_files(str(root)) == {"gfx/interface/kept.dds"}
    assert validator._find_all_gfx_files() == [gfx]


# --- .gfx reference resolution ----------------------------------------------

_LOOKUP = vut.build_texture_lookup(["gfx/a/icon.dds", "gfx/b/Icon.dds"])

# case: (reference, textures it loads)
_RESOLVE_CASES = {
    "full path on disk": ("gfx/a/icon.dds", ["gfx/a/icon.dds"]),
    "full path in other case": ("GFX/A/ICON.dds", ["gfx/a/icon.dds"]),
    "full path gone, same name elsewhere": ("gfx/old/icon.dds", []),
    "bare filename": ("icon.dds", ["gfx/a/icon.dds", "gfx/b/Icon.dds"]),
    "bare filename nowhere": ("absent.dds", []),
}


@pytest.mark.parametrize("case", _RESOLVE_CASES.values(), ids=_RESOLVE_CASES.keys())
def test_texture_reference_resolution(case):
    reference, expected = case
    resolved = vut._resolve_texture_ref(reference, _LOOKUP)
    assert sorted(resolved) == expected


def test_gfx_reference_resolves_by_basename_for_entity_textures(tmp_path):
    path = _write(
        tmp_path / "gfx" / "models" / "unit.gfx",
        'objectTypes = {\n\tpdxmesh = {\n\t\ttexture_diffuse = "unit_diffuse.dds"\n\t}\n}\n',
    )
    vut._textures_init(
        str(tmp_path), vut.build_texture_lookup(["gfx/models/deep/unit_diffuse.dds"])
    )
    resolved, raw = vut.process_gfx_file(path)

    assert resolved == {"gfx/models/deep/unit_diffuse.dds"}
    assert raw == {"unit_diffuse.dds"}


def test_gfx_file_resolves_main_and_animation_textures_quoted_or_bare(tmp_path):
    path = _write(
        tmp_path / "interface" / "icons.gfx",
        "spriteTypes = {\n"
        "\tspriteType = {\n"
        "\t\tname = GFX_ok\n"
        "\t\ttexturefile = gfx/interface/used.dds\n"
        "\t\tanimation = {\n"
        '\t\t\tanimationtexturefile = "gfx/interface/shine.dds"\n'
        "\t\t}\n"
        "\t}\n"
        "}\n",
    )
    textures = {"gfx/interface/used.dds", "gfx/interface/shine.dds"}
    vut._textures_init(str(tmp_path), vut.build_texture_lookup(textures))

    assert vut.process_gfx_file(path) == (textures, textures)


def test_gfx_file_resolves_progress_bar_and_mask_textures(tmp_path):
    path = _write(
        tmp_path / "interface" / "bars.gfx",
        "spriteTypes = {\n"
        "\tprogressbartype = {\n"
        '\t\tname = "GFX_bar"\n'
        '\t\ttextureFile1 = "gfx/interface/bar_full.dds"\n'
        '\t\ttextureFile2 = "gfx/interface/bar_empty.dds"\n'
        "\t}\n"
        "\tspriteType = {\n"
        '\t\tname = "GFX_medal"\n'
        '\t\ttexturefile = "gfx/interface/medal.dds"\n'
        '\t\tanimation = { animationmaskfile = "gfx/interface/medal_mask.dds" }\n'
        "\t}\n"
        "}\n",
    )
    textures = {
        "gfx/interface/bar_full.dds",
        "gfx/interface/bar_empty.dds",
        "gfx/interface/medal.dds",
        "gfx/interface/medal_mask.dds",
    }
    vut._textures_init(str(tmp_path), vut.build_texture_lookup(textures))

    assert vut.process_gfx_file(path) == (textures, textures)


def test_gui_texture_and_other_case_path_count_as_used(tmp_path):
    _write(tmp_path / "gfx" / "interface" / "Tiles_Dialog.dds")
    _write(tmp_path / "gfx" / "interface" / "icon.dds")
    _write(tmp_path / "gfx" / "interface" / "orphan.dds")
    _write(
        tmp_path / "interface" / "core.gui",
        'guiTypes = {\n\teditBoxType = {\n\t\tname = "edit"\n'
        '\t\ttextureFile = "gfx\\\\interface\\\\tiles_dialog.dds"\n\t}\n}\n',
    )
    _write_sprite(tmp_path, "GFX/Interface/icon.dds", write_texture=False)

    validator = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_unused_textures()

    assert [issue.message for issue in validator._issues] == [
        "gfx/interface/orphan.dds"
    ]


def test_gfx_file_with_bytes_that_are_not_utf8_is_still_read(tmp_path):
    # Vanilla .gfx files carry Windows-1252 comments.
    path = _write(
        tmp_path / "interface" / "core.gfx",
        binary=b'# caf\xe9\nspriteType = {\n\ttexturefile = "gfx/interface/v.tga"\n}\n',
    )
    vut._textures_init(str(tmp_path), {})
    assert vut.process_gfx_file(path) == (set(), {"gfx/interface/v.tga"})


def test_gfx_file_behind_a_symlinked_directory_is_still_read(tmp_path):
    # Steam libraries are commonly reached through a symlink.
    _write(
        tmp_path / "real" / "interface" / "core.gfx",
        'spriteType = {\n\ttexturefile = "gfx/interface/v.tga"\n}\n',
    )
    try:
        (tmp_path / "link").symlink_to(tmp_path / "real", target_is_directory=True)
    except OSError:
        pytest.skip("symlinks unavailable on this platform")
    vut._textures_init(str(tmp_path), {})
    path = str(tmp_path / "link" / "interface" / "core.gfx")
    assert vut.process_gfx_file(path) == (set(), {"gfx/interface/v.tga"})


def test_unreadable_gfx_file_resolves_nothing(tmp_path):
    vut._textures_init(str(tmp_path), {})
    assert vut.process_gfx_file(str(tmp_path / "absent.gfx")) == (set(), set())


def test_sprite_texture_map_skips_incomplete_and_unbalanced_blocks(tmp_path):
    path = _write(
        tmp_path / "interface" / "icons.gfx",
        "spriteTypes = {\n"
        '\tspriteType = {\n\t\tname = "GFX_ok"\n\t\ttexturefile = "gfx//a//b.dds"\n\t}\n'
        '\tspriteType = {\n\t\ttexturefile = "gfx/nameless.dds"\n\t}\n'
        '\tspriteType = {\n\t\tname = "GFX_no_texture"\n\t}\n'
        "}\n"
        '\tspriteType = {\n\t\tname = "GFX_unbalanced"\n',
    )
    assert vut._sprite_name_to_texture([path]) == {"GFX_ok": "gfx/a/b.dds"}


def test_sprite_texture_map_reads_unquoted_texturefile(tmp_path):
    path = _write(
        tmp_path / "interface" / "icons.gfx",
        "spriteTypes = {\n"
        '\tspriteType = {\n\t\tname = "GFX_ok"\n'
        "\t\ttexturefile = gfx/a/b.dds\n\t}\n"
        "}\n",
    )
    assert vut._sprite_name_to_texture([path]) == {"GFX_ok": "gfx/a/b.dds"}


# --- references by convention ----------------------------------------------

# case: (file, its text, texture it uses)
_CONVENTION_CASES = {
    "bitmapfont stem": (
        "interface/core.gfx",
        'bitmapfont = {\n\tname = "f"\n\tfontfiles = { "gfx/fonts/type16" }\n}\n',
        "gfx/fonts/type16.dds",
    ),
    "particle asset": (
        "gfx/particles/engine/prop.asset",
        'particle = {\n\ttexture = {\n\t\tfile="gfx/particles/prop.dds"\n\t}\n}\n',
        "gfx/particles/prop.dds",
    ),
    "achievement icon": (
        "common/achievements/a.txt",
        "unique_id = x\nwin_big = {\n\tpossible = { always = yes }\n}\n",
        "gfx/achievements/win_big_not_eligible.dds",
    ),
}


@pytest.mark.parametrize(
    "path, text, texture", _CONVENTION_CASES.values(), ids=_CONVENTION_CASES.keys()
)
def test_texture_loaded_by_convention_counts_as_used(tmp_path, path, text, texture):
    _write(tmp_path / texture)
    orphan = os.path.dirname(texture) + "/orphan.dds"
    _write(tmp_path / orphan)
    _write(tmp_path / path, text)

    validator = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_unused_textures()

    assert [issue.message for issue in validator._issues] == [orphan]


# --- game-script references -------------------------------------------------


def test_texture_reference_patterns_cover_portrait_picture_and_paths():
    content = (
        'portrait = "gfx/leaders/USA/leader.dds"\n'
        'picture = "gfx\\\\events/event.tga"\n'
        'texture = "gfx//interface//icon.png"\n'
        'unrelated = "common/ideas/x.txt"\n'
    )
    assert vut._extract_texture_refs(content) == {
        "gfx/leaders/USA/leader.dds",
        "gfx/events/event.tga",
        "gfx/interface/icon.png",
    }


def test_game_file_references_match_by_path_and_by_basename(tmp_path):
    path = _write(
        tmp_path / "common" / "characters" / "USA.txt",
        'portrait = "gfx/leaders/USA/leader.dds"\nportrait = "moved.dds"\n',
    )
    vut._textures_init(
        str(tmp_path),
        vut.build_texture_lookup(
            ["gfx/leaders/USA/leader.dds", "gfx/leaders/deep/moved.dds"]
        ),
    )
    assert vut.process_game_file(path) == {
        "gfx/leaders/USA/leader.dds",
        "gfx/leaders/deep/moved.dds",
    }


def test_unreadable_game_file_matches_nothing(tmp_path):
    vut._textures_init(str(tmp_path), {})
    assert vut.process_game_file(str(tmp_path / "absent.txt")) == set()


def test_game_file_scan_does_not_descend_into_hidden_directories(tmp_path):
    _write(
        tmp_path / "common" / "characters" / "USA.txt",
        'portrait = "gfx/leaders/USA/leader.dds"\n',
    )
    _write(
        tmp_path / "common" / ".claude" / "scratch.txt",
        'portrait = "gfx/leaders/USA/scratch.dds"\n',
    )
    _write(tmp_path / "gfx" / "leaders" / "USA" / "leader.dds")
    _write(tmp_path / "gfx" / "leaders" / "USA" / "scratch.dds")

    validator = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_unused_textures()

    unused = {issue.message for issue in validator._issues}
    assert "gfx/leaders/USA/leader.dds" not in unused
    assert "gfx/leaders/USA/scratch.dds" in unused


# --- .mesh references -------------------------------------------------------


_PDXMESH = 'objectTypes = {{\n\tpdxmesh = {{\n\t\t{}file = "{}"\n\t}}\n}}\n'

# case: (file naming the pdxmesh, mesh path it names, commented out, in vanilla)
_MESH_REF_CASES = {
    "entity asset": ("gfx/entities/u.asset", "gfx/models/unit.mesh", False, False),
    "interface gfx": ("interface/u.gfx", "gfx/models/unit.mesh", False, False),
    "other case": ("gfx/entities/u.gfx", "GFX/Models/Unit.mesh", False, False),
    "vanilla entity": ("gfx/entities/u.asset", "gfx/models/unit.mesh", False, True),
    "commented out": ("gfx/entities/u.asset", "gfx/models/unit.mesh", True, False),
    "other mesh": ("gfx/entities/u.asset", "gfx/models/other.mesh", False, False),
}


@pytest.mark.parametrize(
    "entity, mesh, commented, vanilla",
    _MESH_REF_CASES.values(),
    ids=_MESH_REF_CASES.keys(),
)
def test_mesh_counts_only_when_a_pdxmesh_uses_it(
    tmp_path, entity, mesh, commented, vanilla
):
    mod, install = tmp_path / "mod", tmp_path / "vanilla"
    _write(mod / "gfx" / "models" / "unit_diffuse.dds")
    _write(
        mod / "gfx" / "models" / "unit.mesh",
        binary=b"\x00\x01pdxmesh\x00unit_diffuse.dds\x00\xff",
    )
    _write(
        (install if vanilla else mod) / entity,
        _PDXMESH.format("# " if commented else "", mesh),
    )
    install.mkdir(exist_ok=True)

    validator = Validator(
        mod_path=str(mod), use_colors=False, workers=1, hoi4_path=str(install)
    )
    validator.validate_unused_textures()

    used = not commented and mesh.lower() == "gfx/models/unit.mesh"
    unused = sorted(issue.message for issue in validator._issues)
    assert unused == (
        [] if used else ["gfx/models/unit.mesh", "gfx/models/unit_diffuse.dds"]
    )


# --- loc text icons ---------------------------------------------------------


def test_text_icon_with_a_stale_sprite_path_uses_no_texture(tmp_path):
    _write(tmp_path / "gfx" / "moved" / "icon.dds")
    _write(
        tmp_path / "interface" / "icons.gfx",
        'spriteType = {\n\tname = "GFX_icon"\n\ttexturefile = "gfx/old/icon.dds"\n}\n',
    )
    _write(
        tmp_path / "localisation" / "english" / "a_l_english.yml",
        'l_english:\n A:0 "£icon"\n',
    )

    validator = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_unused_textures()

    assert validator.text_icon_referenced_textures == set()


def test_text_icon_scan_tolerates_an_unreadable_loc_path(tmp_path):
    (tmp_path / "localisation" / "english" / "broken_l_english.yml").mkdir(parents=True)
    validator = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    assert validator._get_text_icon_referenced_textures() == set()


def test_duplicate_basenames_share_one_lookup_entry(tmp_path):
    _write(tmp_path / "gfx" / "a" / "icon.dds")
    _write(tmp_path / "gfx" / "b" / "icon.dds")

    validator = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    validator.validate_unused_textures()

    assert sorted(validator.texture_lookup["icon.dds"]) == [
        "gfx/a/icon.dds",
        "gfx/b/icon.dds",
    ]


# --- HOI4 install detection -------------------------------------------------


def test_provided_install_path_is_used(tmp_path):
    install = tmp_path / "hoi4"
    install.mkdir()
    validator = Validator(
        mod_path=str(tmp_path), use_colors=False, workers=1, hoi4_path=str(install)
    )
    assert validator.hoi4_path == str(install)


def test_provided_install_path_that_does_not_exist_is_dropped(tmp_path):
    validator = Validator(
        mod_path=str(tmp_path),
        use_colors=False,
        workers=1,
        hoi4_path=str(tmp_path / "absent"),
    )
    assert validator.hoi4_path is None
    assert any("does not exist" in line for line in validator.output_lines)


def test_auto_detected_install_is_used(tmp_path, monkeypatch):
    install = tmp_path / "detected"
    install.mkdir()
    monkeypatch.setattr(vut, "find_hoi4_install", lambda: str(install))
    validator = Validator(mod_path=str(tmp_path), use_colors=False, workers=1)
    assert validator.hoi4_path == str(install)


# --- missing-texture verdict ------------------------------------------------


def _missing_validator(tmp_path, raw_refs, **kwargs):
    validator = Validator(mod_path=str(tmp_path), use_colors=False, workers=1, **kwargs)
    validator.texture_files = vut.find_texture_files(str(tmp_path))
    validator.texture_lookup = vut.build_texture_lookup(validator.texture_files)
    validator.raw_referenced_textures = set(raw_refs)
    return validator


def test_bare_filename_found_anywhere_under_gfx_is_not_missing(tmp_path):
    _write(tmp_path / "gfx" / "deep" / "icon.dds")
    validator = _missing_validator(tmp_path, {"icon.dds"})
    validator.validate_missing_textures()
    assert validator.missing_count == 0


def test_reference_to_a_non_texture_file_on_disk_is_not_missing(tmp_path):
    # Flags are excluded from the texture index by design, but the file is
    # really there, so a .gfx pointing at one is not a broken reference.
    _write(tmp_path / "gfx" / "flags" / "USA.tga")
    validator = _missing_validator(tmp_path, {"gfx/flags/USA.tga"})
    validator.validate_missing_textures()
    assert validator.missing_count == 0


def test_vanilla_referenced_texture_is_not_missing(tmp_path):
    validator = _missing_validator(tmp_path, {"gfx/interface/vanilla_icon.dds"})
    validator.vanilla_raw_referenced_textures = {"gfx/interface/vanilla_icon.dds"}
    validator.validate_missing_textures()
    assert validator.missing_count == 0


def test_texture_present_in_the_install_but_undeclared_is_not_missing(tmp_path):
    install = tmp_path / "hoi4"
    _write(install / "gfx" / "interface" / "atlas.dds")
    validator = _missing_validator(
        tmp_path, {"gfx/interface/atlas.dds"}, hoi4_path=str(install)
    )
    validator.validate_missing_textures()
    assert validator.missing_count == 0


def test_missing_texture_is_only_a_warning_without_an_install(tmp_path):
    validator = _missing_validator(tmp_path, {"gfx/absent/icon.dds"})
    validator.validate_missing_textures()

    assert validator.missing_count == 1
    assert validator.errors_found == 0
    assert validator.warnings_found == 1


def test_missing_texture_is_an_error_with_an_install(tmp_path):
    install = tmp_path / "hoi4"
    install.mkdir()
    validator = _missing_validator(
        tmp_path, {"gfx/absent/icon.dds"}, hoi4_path=str(install)
    )
    validator.validate_missing_textures()

    assert validator.errors_found == 1
    assert validator.warnings_found == 0


# --- full run ---------------------------------------------------------------


def test_full_run_reports_unused_and_missing_without_an_install(tmp_path):
    _write(tmp_path / "gfx" / "interface" / "orphan.dds")
    _write_sprite(tmp_path, "gfx/absent/icon.dds", write_texture=False)

    validator = run_validator(Validator, tmp_path)

    assert validator.unused_count == 1
    assert validator.missing_count == 1
    messages = {issue.message for issue in validator._issues}
    assert "gfx/interface/orphan.dds" in messages
    assert "gfx/absent/icon.dds" in messages


def test_full_run_with_an_install_scans_vanilla_too(tmp_path):
    install = tmp_path / "hoi4"
    _write(install / "gfx" / "interface" / "vanilla.dds")
    _write(
        install / "interface" / "core.gfx",
        'spriteType = {\n\tname = "GFX_v"\n\ttexturefile = "gfx/interface/vanilla.dds"\n}\n',
    )
    _write(tmp_path / "gfx" / "interface" / "orphan.dds")
    _write_sprite(tmp_path, "gfx/interface/vanilla.dds", write_texture=False)

    validator = run_validator(Validator, tmp_path, hoi4_path=str(install))

    # The mod's reference points at vanilla art, so it is neither a mod texture
    # nor a missing one.
    assert "gfx/interface/vanilla.dds" in validator.vanilla_raw_referenced_textures
    assert "  Texture references in vanilla .gfx files: 1" in validator.output_lines
    assert validator.missing_count == 0
    assert validator.unused_count == 1


def test_full_run_reports_a_sprite_whose_file_only_exists_in_another_folder(tmp_path):
    _write(tmp_path / "gfx" / "interface" / "other" / "icon.dds")
    _write_sprite(tmp_path, "gfx/interface/own/icon.dds", write_texture=False)

    validator = run_validator(Validator, tmp_path)

    assert validator.missing_count == 1
    assert validator.unused_count == 1
    assert {issue.message for issue in validator._issues} == {
        "gfx/interface/own/icon.dds",
        "gfx/interface/other/icon.dds",
    }


def test_full_run_with_an_install_errors_on_a_reference_nothing_can_resolve(tmp_path):
    install = tmp_path / "hoi4"
    install.mkdir()
    _write_sprite(tmp_path, "gfx/absent/icon.dds", write_texture=False)

    validator = run_validator(Validator, tmp_path, hoi4_path=str(install))

    assert validator.missing_count == 1
    assert validator.errors_found == 1


@pytest.mark.parametrize("quoted", (True, False))
def test_present_texturefile_is_used_quoted_or_not(tmp_path, quoted):
    _write_sprite(tmp_path, "gfx/interface/used.dds", quoted=quoted)
    validator = run_validator(Validator, tmp_path)
    assert (validator.unused_count, validator.missing_count) == (0, 0)
    assert validator._issues == []


def test_unquoted_missing_texturefile_is_reported(tmp_path):
    _write_sprite(tmp_path, "gfx/absent/icon.dds", quoted=False, write_texture=False)
    validator = run_validator(Validator, tmp_path)
    assert validator.missing_count == 1
    assert "gfx/absent/icon.dds" in {issue.message for issue in validator._issues}


def test_hoi4_path_argument_is_registered():
    parser = argparse.ArgumentParser()
    vut.add_extra_args(parser)
    assert parser.parse_args(["--hoi4-path", "/opt/hoi4"]).hoi4_path == "/opt/hoi4"
