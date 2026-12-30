"""Read-only sharing inventory, independent consumers and measured storage."""

import json

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")

import optimise_models
import pdx_mesh
from shared.suite import MESH_QUAD, dds_texture, mesh_root, rigid_part, with_material

CLOTH = dds_texture(64, 64, body=bytes(2048))
SOURCE = "gfx/outfits/silk.dds"
TARGET = "gfx/fabric/blue.dds"
TRIM = "gfx/outfits/trim.dds"
PAIR = ["--pair", SOURCE, TARGET]
MODEL = "gfx/models/window.mesh"
CONFIG = "interface/window.gfx"


def _put(root, path, data):
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(data)


def _panel(diffuse, **slots):
    return pdx_mesh.write(with_material(mesh_root(MESH_QUAD), diff=diffuse, **slots))


def _run(root, capsys, *args, code=0):
    assert optimise_models.main(["sharing", "--root", str(root), *args]) == code
    return json.loads(capsys.readouterr().out)


def test_inventory_matches_only_exact_files_and_rendered_diffuse_changes(
    tmp_path, capsys
):
    for path in [SOURCE, TARGET]:
        _put(tmp_path, path, CLOTH)
    _put(tmp_path, TRIM, CLOTH[:-1] + b"x")
    _put(tmp_path, MODEL, _panel("blue.dds", n="cloth.dds"))
    _put(tmp_path, "gfx/shop.mesh", _panel("long green.dds", n="cloth.dds"))
    _put(tmp_path, "gfx/wall.mesh", _panel("blue.dds", n="other.dds"))
    report = _run(tmp_path, capsys, "gfx", SOURCE)
    assert report == _run(tmp_path, capsys, "gfx/shop.mesh", "gfx")
    textures, models = report["candidates"]
    assert [row["path"] for row in textures] == [TARGET, SOURCE]
    assert textures[0]["display_size"] == "2.12 KiB"
    assert [row["diffuse"][0]["name"] for row in models] == [
        "blue.dds",
        "long green.dds",
    ]
    assert models[0]["match_sha256"] == models[1]["match_sha256"]
    assert models[0]["sha256"] != models[1]["sha256"]
    assert "gross_bytes" not in report


@pytest.mark.parametrize(
    "change", ["shader", "u0", "w", "transform", "shape", "collision"]
)
def test_same_size_mesh_with_other_changes_is_not_a_twin(tmp_path, capsys, change):
    root = with_material(
        mesh_root(rigid_part(), {**MESH_QUAD, "shader": "Collision"}, joints=2),
        diff="blue.dds",
    )
    part, collision = pdx_mesh.mesh_parts(root)
    joint = part.shape.child("skeleton").children[0]
    joint.props["tx"] = ("f", np.zeros(12))
    original = pdx_mesh.write(root)
    if change == "shader":
        part.mesh.child("material").props["shader"] = ("s", [b"PdxMeshAdvancEd\0"])
    elif change == "shape":
        part.shape.name = "shape9"
    elif change == "collision":
        collision.mesh.child("material").props["diff"] = ("s", [b"pink.dds\0"])
    else:
        node, prop = {
            "u0": (part.mesh, "u0"),
            "w": (part.skin, "w"),
            "transform": (joint, "tx"),
        }[change]
        values = node.props[prop][1].copy()
        values[0] += 0.001
        node.props[prop] = ("f", values)
    candidate = pdx_mesh.write(root)
    assert len(original) == len(candidate)
    _put(tmp_path, MODEL, original)
    _put(tmp_path, "gfx/other.mesh", candidate)
    assert not _run(tmp_path, capsys, "gfx")["candidates"]


@pytest.fixture
def fabrics(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    for path in (SOURCE, TRIM, TARGET):
        _put(old, path, CLOTH)
    _put(new, TARGET, CLOTH)
    _put(old, MODEL, _panel("SILK.dds", spec="trim.dds"))
    _put(new, MODEL, _panel("blue.dds", spec="blue.dds"))
    _put(old, CONFIG, b'# "silk.dds"\ntexturefile="gfx\\outfits\\silk.dds"\n')
    _put(new, CONFIG, b'# "silk.dds"\ntexturefile="gfx/fabric/blue.dds"\n')
    return old, new


def test_consumers_and_actual_net_with_shared_target(fabrics, capsys):
    old, new = fabrics
    args = [*PAIR, "--pair", TRIM, TARGET]
    plan = _run(old, capsys, *args)
    assert "net_bytes" not in plan
    assert plan["consumers_before"]["silk.dds"]["references"] == [
        {
            "path": MODEL,
            "shape": "shape0",
            "index": 0,
            "slot": "texture_diffuse",
            "literal": "SILK.dds",
        },
        {
            "path": CONFIG,
            "line": 2,
            "literal": SOURCE,
            "owner": [],
            "slot": "texturefile",
        },
    ]
    overhead = b"# additional config\r\n"
    _put(new, CONFIG, (new / CONFIG).read_bytes() + overhead)
    report = _run(old, capsys, *args, "--after", str(new))
    assert report["gross_bytes"] == len(CLOTH) * 2
    assert report["config_delta_bytes"] == len(overhead) - 1
    assert (
        report["net_bytes"]
        == report["before_bytes"] - report["after_bytes"]
        == 2 * len(CLOTH) - len(overhead) + 1
    )
    assert len(report["consumers_after"]["blue.dds"]["references"]) == 3
    assert (old / SOURCE).read_bytes() == (new / TARGET).read_bytes() == CLOTH


@pytest.mark.parametrize(
    "kind,reason",
    [
        ("same", "source or reference remains"),
        ("stale", "source or reference remains"),
        ("lost", "consumer references lost"),
        ("changed", "modified target"),
        ("extra", "unexplained size change"),
        ("alias", "ambiguous filename"),
        ("growth", "no net reduction"),
    ],
)
def test_hold_if_accounting_or_references_fail(fabrics, capsys, kind, reason):
    old, new = fabrics
    if kind == "same":
        new = old
    elif kind == "stale":
        _put(new, MODEL, (old / MODEL).read_bytes())
    elif kind == "lost":
        _put(new, CONFIG, b'texturefile="other_silk.dds"')
    elif kind == "changed":
        _put(new, TARGET, CLOTH[:-1] + b"!")
    elif kind == "extra":
        _put(old, "gfx/misc.bin", b"other savings")
    elif kind == "alias":
        _put(old, "gfx/SILK.DDS", CLOTH)
    else:
        _put(new, CONFIG, (new / CONFIG).read_bytes() + b" " * 5000)
    report = _run(
        old, capsys, *PAIR, "--pair", TRIM, TARGET, "--after", str(new), code=1
    )
    assert any(reason in hold for hold in report["holds"])


@pytest.mark.parametrize(
    "args,reason",
    [
        ([], "specify input"),
        (["gfx/nonexistent"], "no DDS"),
        ([*PAIR, *PAIR], "unique"),
        ([*PAIR, "--pair", TARGET, TRIM], "unique"),
        (["--pair", "gfx/missing.dds", TARGET], "missing input"),
        (["--pair", MODEL, TARGET], "not sharing candidates"),
    ],
)
def test_invalid_plan(fabrics, capsys, args, reason):
    with pytest.raises(SystemExit, match=reason):
        _run(fabrics[0], capsys, *args)


@pytest.mark.parametrize(
    "path,data,reason",
    [
        (SOURCE, CLOTH[:-1], "truncated"),
        (MODEL, b"@@b@", "rendered triangles"),
        (MODEL, _panel("bad"), "invalid diffuse"),
    ],
)
def test_incomplete_inputs(tmp_path, capsys, path, data, reason):
    _put(tmp_path, path, data)
    with pytest.raises(SystemExit, match=reason):
        _run(tmp_path, capsys, path)


@pytest.mark.parametrize(
    "change,reason",
    [
        ("exact", None),
        ("wrong_path", "unresolved path"),
        ("absolute", "unresolved path"),
        ("rooted_gfx", None),
        ("variant_path", None),
        ("wrong_owner", "consumer references lost"),
        ("diffuse", "verify effective diffuse"),
    ],
)
def test_mesh_consumer_identity(tmp_path, capsys, change, reason):
    old, new = tmp_path / "base", tmp_path / "result"
    target = "gfx/models/panel.mesh"
    mesh = _panel("blue.dds")
    _put(old, MODEL, _panel("cream.dds") if change == "diffuse" else mesh)
    for root in (old, new):
        _put(root, target, mesh)
        first = MODEL if root == old else target
        second = "display"
        if root == new and change == "wrong_path":
            first = "gfx/wrong/panel.mesh"
        if root == new and change == "absolute":
            first = "/panel.mesh"
        if change == "rooted_gfx":
            first = "/" + first
        if root == new and change == "wrong_owner":
            second = "window"
        assignment = f'file = "{first}"'
        if change == "variant_path":
            assignment = f'variant = {{ pdxmesh = "{first}" }}'
        _put(
            root,
            "gfx/models/shop.gfx",
            (
                f"pdxmesh = {{ name = window {assignment} }}\n"
                f'pdxmesh = {{ NAME = {second} file = "{target}" }}\n'
            ).encode(),
        )
    report = _run(
        old,
        capsys,
        "--pair",
        MODEL,
        target,
        "--after",
        str(new),
        code=int(bool(reason)),
    )
    if reason:
        assert any(reason in hold for hold in report["holds"])
    else:
        assert report["net_bytes"] == len(mesh) + 1


@pytest.mark.parametrize(
    "before,after,lost",
    [
        (
            "lod = { distance = 40 pdxmesh = low SLOT }",
            "lod = { distance = 40 pdxmesh = low SLOT }",
            False,
        ),
        (
            "lod = { distance = 40 pdxmesh = low SLOT }",
            "lod = { distance = 80 pdxmesh = low SLOT }",
            True,
        ),
        (
            "variant = { weight = 1 pdxmesh = left SLOT }",
            "variant = { weight = 1 pdxmesh = right SLOT }",
            True,
        ),
        (
            "variant = { weight = 1 pdxmesh = left SLOT }",
            "variant = { weight = 2 pdxmesh = left SLOT }",
            True,
        ),
        ("lod1 = { distance = 40 SLOT }", "lod1 = { distance = 80 SLOT }", True),
        ("lod_1 = { distance = 40 SLOT }", "lod_1 = { distance = 80 SLOT }", True),
        (
            "variant = { weight = 1 file = a.mesh SLOT } variant = { weight = 1 file = b.mesh }",
            "variant = { weight = 1 file = b.mesh SLOT } variant = { weight = 1 file = a.mesh }",
            True,
        ),
        (
            "variant = { weight = 1 file = a.mesh SLOT } variant = { weight = 1 file = a.mesh }",
            "variant = { weight = 1 file = a.mesh } variant = { weight = 1 file = a.mesh SLOT }",
            True,
        ),
        ("variant = { mesh = a.mesh SLOT }", "variant = { mesh = b.mesh SLOT }", True),
        (
            "variant = { pdxmesh = a.mesh SLOT }",
            "variant = { pdxmesh = b.mesh SLOT }",
            True,
        ),
    ],
)
def test_selector_override_owner(tmp_path, capsys, before, after, lost):
    old, new = tmp_path / "before", tmp_path / "after"
    _put(old, SOURCE, CLOTH)
    for root, selector, texture in (
        (old, before, "silk.dds"),
        (new, after, "blue.dds"),
    ):
        _put(root, TARGET, CLOTH)
        setting = (
            f"meshsettings = {{ name = pane index = 0 texture_diffuse = {texture} }}"
        )
        block = selector.replace("SLOT", setting)
        _put(
            root,
            "gfx/entities/shop.gfx",
            f"pdxmesh = {{ name = display {block} }}".encode(),
        )
    report = _run(old, capsys, *PAIR, "--after", str(new), code=int(lost))
    assert report["holds"] == ([f"consumer references lost: {TARGET}"] if lost else [])


@pytest.mark.parametrize("prop,kind", [("p", "i"), ("tri", "f"), ("tri", "i")])
def test_invalid_arrays_cannot_supply_twin_or_weld_evidence(
    tmp_path, capsys, prop, kind
):
    root = mesh_root(MESH_QUAD)
    props = pdx_mesh.mesh_parts(root)[0].mesh.props
    values = props[prop][1].copy()
    values[0] = 199
    props[prop] = kind, values
    _put(tmp_path, MODEL, pdx_mesh.write(root))
    with pytest.raises(SystemExit, match="invalid mesh|unsafe geometry"):
        _run(tmp_path, capsys, MODEL)
    path = str(tmp_path / MODEL)
    assert optimise_models.main(["check", path, path, "--exact-dedup", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["failures"]


def test_unbound_source_is_a_hold_even_when_bytes_match(tmp_path, capsys):
    for path in (SOURCE, TARGET):
        _put(tmp_path, path, CLOTH)
    _put(tmp_path, MODEL, _panel("other.dds"))
    _put(tmp_path, CONFIG, b'texturefile="other.dds"')
    report = _run(tmp_path, capsys, *PAIR, code=1)
    assert report["holds"] == [f"no source reference found: {SOURCE}"]


def test_unreadable_materials_stop_the_consumer_scan(fabrics, capsys):
    old, _ = fabrics
    _put(old, MODEL, b"@@b@!")
    with pytest.raises(SystemExit, match="window.mesh: cannot inspect materials"):
        _run(old, capsys, *PAIR)


def test_relative_mesh_assignment_and_matching_binaries(tmp_path, capsys):
    other = "gfx/models/panel.mesh"
    mesh = pdx_mesh.write(mesh_root(MESH_QUAD))
    for path in (MODEL, other):
        _put(tmp_path, path, mesh)
    _put(
        tmp_path,
        "gfx/models/shop.asset",
        b'pdxmesh = { name = shop file = "window.mesh" }',
    )
    report = _run(tmp_path, capsys, "--pair", MODEL, other)
    assert report["assets"][MODEL]["diffuse"] == []
    assert report["gross_bytes"] == len(mesh)
