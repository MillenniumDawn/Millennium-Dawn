"""Tests for entity clone and attachment references."""

import pytest
import validate_entity_references as V
from shared.suite import (
    run_validator,
    write_tree,
)

_ENTITY = "gfx/entities/child.asset"
_PARENT = "gfx/models/units/parent.gfx"

# case: (entity body, expected (category, target, line) findings)
_REFERENCES = {
    "missing clone": ('clone = "absent"', [("entity-missing-clone", "absent", 3)]),
    "missing attachment": (
        'attach = { name = "slot"\n hand = "absent" }',
        [("entity-missing-attach", "absent", 4)],
    ),
    "declared in another file": ('clone = "MOD_PARENT"', []),
    "vanilla attachment": ("attach = { name = slot hand = Vanilla_Parent }", []),
    "comment": ('# clone = "absent"', []),
    "quoted field": ('label = "clone = absent"', []),
    "nested field": ('state = { clone = "absent" }', []),
}


@pytest.mark.parametrize("body, expected", _REFERENCES.values(), ids=_REFERENCES)
def test_entity_references(tmp_path, monkeypatch, body, expected):
    manifest = tmp_path / "vanilla_entities.txt"
    write_tree(
        tmp_path,
        {
            manifest.name: "# manifest\nvanilla_parent\n",
            _PARENT: "entity = { name = mod_parent }\n",
            _ENTITY: f'entity = {{\n name = "child"\n {body}\n}}\n',
        },
    )
    monkeypatch.setattr(V, "VANILLA_ENTITIES", manifest)
    validator = run_validator(V.Validator, tmp_path)

    assert [(i.category, i.line) for i in validator._issues] == [
        (category, line) for category, _target, line in expected
    ]
    for issue, (_, target, _) in zip(validator._issues, expected, strict=True):
        assert issue.file == _ENTITY and issue.severity == "warning"
        assert f"target '{target}'" in issue.message


def test_staged_definition_removal_checks_unchanged_reference(tmp_path, monkeypatch):
    write_tree(tmp_path, {_ENTITY: "entity = { name = child clone = gone }\n"})
    monkeypatch.setenv("MD_STAGED_FILES", _PARENT)
    validator = run_validator(V.Validator, tmp_path, staged_only=True)

    assert [i.file for i in validator._issues] == [_ENTITY]


_MESH = "gfx/models/units/test.mesh"
_OTHER = "gfx/models/units/other.mesh"
_IDLE = "state = { name = idle event = { node = glow particle = light } }"

# (base fields, child fields, extra mesh selector, missing node, failing mesh)
_NODES = {
    "one of two idle variants": (
        "state = { name = idle event = { node = absent } } " + _IDLE,
        "",
        "",
        "absent",
        _MESH,
    ),
    "child replaces state group": (
        _IDLE,
        "pdxmesh = other state = { name = idle }",
        "",
        None,
        None,
    ),
    "child swaps mesh only": (_IDLE, "pdxmesh = other", "", "glow", _OTHER),
    "inherited locator": (
        _IDLE + " locator = { name = glow }",
        "pdxmesh = other",
        "",
        None,
        None,
    ),
    "child node override": (
        _IDLE,
        "pdxmesh = other node = { name = glow }",
        "",
        None,
        None,
    ),
    "missing on LOD only": (_IDLE, "", "lod = { mesh = other }", "glow", _OTHER),
    "direct file variant": (
        _IDLE,
        "variant = { file = gfx/models/units/other.mesh }",
        "",
        "glow",
        _OTHER,
    ),
    "skeleton joint": (_IDLE.replace("glow", "joint"), "", "", None, None),
    "attachment has its own mesh": (
        _IDLE,
        "pdxmesh = other attach = { hand = base }",
        "",
        "glow",
        _OTHER,
    ),
    "case matters": (_IDLE.replace("glow", "Glow"), "", "", "Glow", _MESH),
    "unavailable game asset": (_IDLE, "pdxmesh = dlc", "", None, None),
    "unknown ancestor": (
        "clone = Vanilla_Parent " + _IDLE,
        "pdxmesh = other",
        "",
        None,
        None,
    ),
    "implicit root": (_IDLE.replace("glow", "root"), "", "", None, None),
    "nested unrelated node": (
        "state = { name = idle sound = { node = absent } }",
        "",
        "",
        None,
        None,
    ),
    "repeat event and clone": (
        _IDLE.replace("glow", "absent") * 2,
        "",
        "",
        "absent",
        _MESH,
    ),
}


@pytest.mark.parametrize(
    "fields, child, selector, missing, mesh", _NODES.values(), ids=_NODES
)
def test_event_nodes(tmp_path, fields, child, selector, missing, mesh):
    write_tree(
        tmp_path,
        {
            _PARENT: f'objectTypes = {{ pdxmesh = {{ name = model file = "test.mesh" {selector} }} '
            'pdxmesh = { name = other file = "other.mesh" } }',
            _ENTITY: f"entity = {{ name = base pdxmesh = MODEL\n {fields}\n}}\n"
            f"entity = {{ name = child clone = base {child} }}",
        },
    )
    data = b"@@b@[object\0[[glow\0[[[skeleton\0[[[[joint\0"
    (tmp_path / _MESH).write_bytes(data + b"[locator\0[[glow\0")
    (tmp_path / _OTHER).write_bytes(data + b"[locators\0[[hand\0")
    validator = run_validator(V.Validator, tmp_path)
    issues = [i for i in validator._issues if i.category == "entity-missing-node"]
    if missing is None:
        assert not issues
        return
    (issue,) = issues
    assert (issue.file, issue.line, issue.severity) == (_ENTITY, 2, "warning")
    assert f"'{missing}'" in issue.message and mesh in issue.message
    if mesh == _OTHER:
        assert "child" in issue.message


@pytest.mark.parametrize("staged", [_ENTITY, _PARENT], ids=["entity", "pdxmesh"])
def test_staged_definition_checks_only_affected_events(tmp_path, monkeypatch, staged):
    write_tree(
        tmp_path,
        {
            _ENTITY: f"entity = {{ name = owner pdxmesh = model {_IDLE} }}",
            _PARENT: 'objectTypes = { pdxmesh = { name = model file = "test.mesh" } }',
            "gfx/entities/unrelated.asset": f"entity = {{ name = unrelated pdxmesh = {_OTHER} {_IDLE} }}",
        },
    )
    for mesh in (_MESH, _OTHER):
        (tmp_path / mesh).write_bytes(b"@@b@[locator\0[[another\0")
    monkeypatch.setenv("MD_STAGED_FILES", staged)

    (issue,) = run_validator(V.Validator, tmp_path, staged_only=True)._issues
    assert (issue.category, issue.file, issue.severity) == (
        "entity-missing-node",
        _ENTITY,
        "warning",
    )
    assert "'glow'" in issue.message and _MESH in issue.message


def test_ambiguous_event_mesh_skips_missing_node(tmp_path):
    mesh = "gfx/models/units/strasse.mesh"
    write_tree(
        tmp_path, {_ENTITY: f"entity = {{ name = owner pdxmesh = {mesh} {_IDLE} }}"}
    )
    path = tmp_path / mesh
    path.parent.mkdir(parents=True)
    data = b"@@b@[locator\0[[another\0"
    path.write_bytes(data)
    (issue,) = run_validator(V.Validator, tmp_path)._issues
    assert issue.category == "entity-missing-node"

    # These names casefold together even on systems that disallow case-only siblings.
    path.with_name("straße.mesh").write_bytes(data)
    assert not run_validator(V.Validator, tmp_path)._issues


def test_staged_mesh_edit_rechecks_unchanged_event(tmp_path, monkeypatch):
    write_tree(
        tmp_path, {_ENTITY: f"entity = {{ name = owner pdxmesh = {_MESH} {_IDLE} }}"}
    )
    path = tmp_path / _MESH
    path.parent.mkdir(parents=True)
    path.write_bytes(b"@@b@[locator\0[[glow\0")
    (tmp_path / _OTHER).write_bytes(b"unreadable")
    read = V.mesh_bindings.AssetTree.data

    def read_selected(tree, name):
        if name == _OTHER:
            raise PermissionError(name)
        return read(tree, name)

    monkeypatch.setattr(V.mesh_bindings.AssetTree, "data", read_selected)
    with (tmp_path / _ENTITY).open("a", encoding="utf-8", newline="") as handle:
        handle.write(f"\nentity = {{ name = unrelated pdxmesh = {_OTHER} {_IDLE} }}")
    monkeypatch.setenv("MD_STAGED_FILES", _MESH)
    assert not run_validator(V.Validator, tmp_path, staged_only=True)._issues
    path.write_bytes(b"@@b@[locator\0[[another\0")
    (issue,) = run_validator(V.Validator, tmp_path, staged_only=True)._issues
    assert issue.category == "entity-missing-node"
    assert issue.file == _ENTITY


@pytest.mark.parametrize(
    "data, expected",
    [
        (b"@@b@", ["entity-unreadable-mesh"]),
        (b"@@b@[locator\0[[glow\0!\x01pf\xff\x00\x00\x00", ["entity-unreadable-mesh"]),
        (b"version https://git-lfs.github.com/spec/v1\n", []),
    ],
)
def test_unknown_mesh_data_is_not_a_missing_socket(tmp_path, data, expected):
    write_tree(
        tmp_path, {_ENTITY: f"entity = {{ name = base pdxmesh = {_MESH} {_IDLE} }}"}
    )
    path = tmp_path / _MESH
    path.parent.mkdir(parents=True)
    path.write_bytes(data)
    assert [
        i.category for i in run_validator(V.Validator, tmp_path)._issues
    ] == expected
