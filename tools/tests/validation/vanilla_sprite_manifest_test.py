"""Tests for the vanilla sprite manifest path in validate_gfx_references.

CI has no HOI4 install, so the committed vanilla_sprites.txt is the only
vanilla cross-reference there; these cover the loader and the shared .gfx
name parser the generator reuses.
"""

import pytest
import validate_gfx_references as vg
import validate_mio_icons
import validate_mios
from shared.suite import write_under


def test_manifest_size_column_is_optional(tmp_path, monkeypatch):
    manifest = tmp_path / "vanilla_sprites.txt"
    manifest.write_text("# header\nGFX_a 33x32\nGFX_b\nGFX_c junk\n", encoding="utf-8")
    monkeypatch.setattr(vg, "_VANILLA_SPRITES_MANIFEST", str(manifest))

    assert vg._load_vanilla_sprite_manifest() == frozenset({"GFX_a", "GFX_b", "GFX_c"})
    assert vg._load_vanilla_sprite_sizes() == {"GFX_a": (33, 32)}


def test_sprite_names_follow_in_place_manifest_updates(tmp_path, monkeypatch):
    manifest = tmp_path / "vanilla_sprites.txt"
    monkeypatch.setattr(vg, "_VANILLA_SPRITES_MANIFEST", str(manifest))
    manifest.write_text("GFX_a 32x32\n", encoding="utf-8")
    assert vg._load_vanilla_sprite_manifest() == {"GFX_a"}
    manifest.write_text("GFX_b 32x32\n", encoding="utf-8")
    assert vg._load_vanilla_sprite_manifest() == {"GFX_b"}


@pytest.mark.parametrize(
    "validator",
    [validate_mio_icons.Validator, validate_mios.Validator],
    ids=["icons", "orgs"],
)
def test_mio_sprites_use_the_install_instead_of_the_manifest(
    tmp_path, monkeypatch, validator
):
    mod = tmp_path / "mod"
    game = tmp_path / "game"
    write_under(mod, "interface/mod.gfx", "spriteType = { name = GFX_mod }")
    write_under(game, "interface/game.gfx", "spriteType = { name = GFX_game }")
    manifest = write_under(tmp_path, "vanilla_sprites.txt", "GFX_outdated\n")
    monkeypatch.setattr(vg, "_VANILLA_SPRITES_MANIFEST", str(manifest))
    monkeypatch.setenv("HOI4_PATH", str(game))

    assert validator(str(mod), workers=1)._sprite_names() == {"GFX_mod", "GFX_game"}


def test_missing_manifest_reads_as_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(
        vg, "_VANILLA_SPRITES_MANIFEST", str(tmp_path / "does_not_exist.txt")
    )
    assert vg._load_vanilla_sprite_manifest() == frozenset()


def test_corrupt_manifest_reads_as_absent(tmp_path, monkeypatch):
    manifest = tmp_path / "vanilla_sprites.txt"
    manifest.write_bytes(b"\xff\xfe\x00 not utf-8 \x80")
    monkeypatch.setattr(vg, "_VANILLA_SPRITES_MANIFEST", str(manifest))
    assert vg._load_vanilla_sprite_manifest() == frozenset()
    assert vg._load_vanilla_sprite_sizes() == {}


def test_sprite_names_from_gfx_text():
    text = (
        "spriteTypes = {\n"
        "\tspriteType = {\n"
        '\t\tname = "GFX_manifest_probe"\n'
        '\t\ttexturefile = "gfx/interface/probe.dds"\n'
        "\t}\n"
        '\t# spriteType = { name = "GFX_commented_out" }\n'
        "}\n"
    )
    assert vg.sprite_names_from_gfx_text(text) == {"GFX_manifest_probe"}


def test_sprite_names_accept_bare_names_and_chart_types():
    text = (
        "spriteTypes = {\n"
        '\tspriteType = { name = GFX_bare_sprite texturefile = "a.dds" }\n'
        '\tpieChartType = { name = "GFX_chart" size = 10 }\n'
        "\tLineChartType = { name = GFX_line_chart size = { x = 1 y = 1 } }\n"
        '\tcircularProgressBarType = { name = "GFX_circular" }\n'
        "\tprogressBarType = { name = GFX_progress }\n"
        '\tspriteType = { name = "GFX_terrain_riviere-koksoak_1" }\n'
        "}\n"
    )
    assert vg.sprite_names_from_gfx_text(text) == {
        "GFX_bare_sprite",
        "GFX_chart",
        "GFX_line_chart",
        "GFX_circular",
        "GFX_progress",
        "GFX_terrain_riviere-koksoak_1",
    }


def test_sprite_names_double_slash_in_quoted_texturefile():
    # `//` inside a quoted texturefile path is not a comment. Stripping it
    # blindly leaves an unterminated quote that drops the sprite definition.
    text = (
        "\tspriteType = {\n"
        '\t\tname = "GFX_slash_probe"\n'
        '\t\ttexturefile = "gfx//interface/politicsview/probe.dds"\n'
        "\t}\n"
        "\tspriteType = {\n"
        '\t\tname = "GFX_after_slash"\n'
        '\t\ttexturefile = "gfx/interface/x.dds"\n'
        "\t}\n"
    )
    assert vg.sprite_names_from_gfx_text(text) == {
        "GFX_slash_probe",
        "GFX_after_slash",
    }
