"""Coincident split corners can carry different minor influences."""

import json

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")
import mesh_seams
import optimise_models
import pdx_mesh
from shared.suite import mesh_plate, mesh_root, rigid_part


def _parts(*vectors):
    parts = []
    for vector in vectors:
        part = rigid_part()
        # Only corner zero coincides across draws.
        part["p"][1:, 2] = len(parts)
        part["ix"][0] = [j for j, _ in vector] + [-1] * (4 - len(vector))
        part["w"][0] = [w for _, w in vector] + [0] * (4 - len(vector))
        parts.append(part)
    root = mesh_root(*parts, joints=2)
    identity = np.eye(4, dtype="<f4")[:, :3].ravel()
    for part in pdx_mesh.mesh_parts(root):
        for joint in part.shape.child("skeleton").children:
            joint.props["tx"] = ("f", identity.copy())
    return root


A = [(0, 1)]
B = [(0, 0.75), (1, 0.25)]


@pytest.mark.parametrize(
    "source,result,expected",
    [
        ((A, A), (A, B), {"new": 1}),
        ((A, B), (A, B), {"inherited": 1}),
        ((A, A, B), (A, B, B), {"changed_membership": 1}),
        ((A, B), (A, A), {"resolved": 1}),
        ((A, B), (A,), {"removed_group": 1, "missing_corners": 1}),
        ((A, A, A), (A, A), {"lost_twin": 1, "missing_corners": 1}),
        ((A, A), (B, B), {"changed": 1}),
        ((B, B), (B, [(1, 0.25), (0, 0.5), (0, 0.25)]), {}),
    ],
)
def test_compare_split_groups(source, result, expected):
    assert mesh_seams.compare(_parts(*source), _parts(*result))["counts"] == expected


def test_farthest_pair_and_minor_joint_cli(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(optimise_models, "REPO_ROOT", tmp_path)
    paths = []
    for name, root in [("a", _parts(A, A, A)), ("b", _parts(B, A, [(1, 1)]))]:
        path = tmp_path / (name + ".mesh")
        path.write_bytes(pdx_mesh.write(root))
        paths.append(str(path))
    clip = pdx_mesh.Node("", 0)
    info = pdx_mesh.Node("info", 1, {"sa": ("i", np.array([1], "<i4"))})
    clip.children.append(info)
    for i in range(2):
        joint = pdx_mesh.Node(f"joint{i}", 2, {"sa": ("s", [b""])})
        for key, arr in {"q": [0, 0, 0, 1], "t": [i * 0.2, 0, 0], "s": [1]}.items():
            joint.props[key] = ("f", np.array(arr, "<f4"))
        info.children.append(joint)
    f = tmp_path / "clip.anim"
    f.write_bytes(pdx_mesh.write(clip))
    assert (
        optimise_models.main(
            [
                "check",
                *paths,
                "--skin-seams",
                "--clip",
                str(f),
                "--socket-joint",
                "joint1",
                "--json",
            ]
        )
        == 0
    )
    seams = json.loads(capsys.readouterr().out)["skin_seams"]
    socket = seams["socket_influences"]
    assert socket["after"]["joint1"]["count"] - socket["before"]["joint1"]["count"] == 2
    assert seams["frames"][0]["after"]["max_separation"] == pytest.approx(0.2)
    assert seams["groups"][0]["after"][0][2] == [["joint0", 0.75], ["joint1", 0.25]]


# Joint counts (before, after), skinned, requested names, existing integrity failures.
_SOCKET_CASES = {
    "unknown-on-existing-rig": ((2, 2), True, ["not_a_joint"], None),
    "known-and-unknown": ((2, 2), True, ["joint0", "not_a_joint"], None),
    "unweighted-skinned-joint": ((2, 2), True, ["joint0"], []),
    "declared-unskinned-joint": ((1, 1), False, ["joint0"], []),
    "declared-only-in-source": ((2, 1), False, ["joint1"], ["skeleton joint1 removed"]),
    "declared-only-in-result": ((1, 2), False, ["joint1"], ["skeleton joint1 added"]),
}


@pytest.mark.parametrize(
    "counts,skinned,joints,failures", _SOCKET_CASES.values(), ids=_SOCKET_CASES
)
def test_socket_joint_requires_a_declaration(
    tmp_path, monkeypatch, capsys, counts, skinned, joints, failures
):
    monkeypatch.setattr(optimise_models, "REPO_ROOT", tmp_path)
    part = rigid_part() if skinned else mesh_plate(cells=2, spike=False)
    sides = ("before", "after")
    paths = []
    for side, count in zip(sides, counts):
        path = tmp_path / f"{side}.mesh"
        path.write_bytes(pdx_mesh.write(mesh_root(part, joints=count)))
        paths.append(str(path))
    args = ["check", *paths, "--skin-seams", "--json"]
    for joint in joints:
        args.extend(["--socket-joint", joint])

    if failures is None:
        with pytest.raises(
            SystemExit, match="not declared in either mesh: not_a_joint"
        ):
            optimise_models.main(args)
        assert not capsys.readouterr().out
        return

    assert optimise_models.main(args) == int(bool(failures))
    report = json.loads(capsys.readouterr().out)
    assert report["failures"] == failures
    for side in sides:
        assert report["skin_seams"]["socket_influences"][side] == {
            joints[0]: {"count": 0, "corners": []}
        }


@pytest.mark.parametrize("index,weight", [(1, 1), (0, -0.1), (0, float("nan"))])
def test_invalid_influences(index, weight):
    with pytest.raises(ValueError, match="invalid joint"):
        mesh_seams._canonical(["root"], [index], [weight])


def test_bone_ids_and_unreferenced_corner():
    before = _parts(A, B)
    after = _parts(A, B)
    draw = pdx_mesh.mesh_parts(after)[1]
    draw.shape.child("skeleton").children.reverse()
    assert mesh_seams.compare(before, after)["counts"] == {"inherited": 1}
    tri = draw.mesh.props["tri"][1].reshape(-1, 3)
    draw.mesh.props["tri"] = ("i", tri[(tri != 0).all(1)].ravel())
    assert mesh_seams.compare(before, after)["counts"] == {
        "removed_group": 1,
        "missing_corners": 1,
    }


def test_posed_minority_separation_uses_full_vectors():
    root = _parts(A, B)
    moved = {
        i: part.arrays()[0].copy()
        for i, part in mesh_seams.mesh_pack.rendered_parts(root)
    }
    moved[1][0, 0] += 0.05
    report = mesh_seams.posed(root, moved)
    assert report["max_separation"] == pytest.approx(0.05)
    assert report["corners"][1]["weights"][-1] == ("joint1", 0.25)
