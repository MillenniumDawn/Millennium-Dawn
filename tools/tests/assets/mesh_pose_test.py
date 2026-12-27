"""Synthetic cut wrist, animation, culling and intentional-space controls."""

import json

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")

import mesh_pose
import optimise_models
import pdx_mesh
from shared.suite import mesh_root, rigid_part


def _clip():
    root = pdx_mesh.Node("", 0)
    info = pdx_mesh.Node("info", 1)
    info.props["sa"] = ("i", np.array([2], "<i4"))
    samples = pdx_mesh.Node("samples", 1)
    root.children.extend([info, samples])
    for i in range(2):
        joint = pdx_mesh.Node(f"joint{i}", 2)
        joint.props["sa"] = ("s", [b"s" if i else b"t"])
        for channel, value in (("s", [1]), ("q", [0, 0, 0, 1]), ("t", [0, 0, 0])):
            joint.props[channel] = ("f", np.asarray(value, "<f4"))
        info.children.append(joint)
    samples.props["t"] = ("f", np.asarray([1, 0, 0, 2, 0, 0], "<f4"))
    samples.props["s"] = ("f", np.asarray([0, 1], "<f4"))
    return root


def _cuff():
    plate = rigid_part()
    plate["ix"][0] = [0, -1, -1, -1]
    root = mesh_root(plate, joints=2)
    part = pdx_mesh.mesh_parts(root)[0]
    for joint in part.shape.child("skeleton").children:
        joint.props["tx"] = ("f", np.eye(4, dtype="<f4")[:, :3].ravel())
    return root, part


@pytest.mark.parametrize("frame, scale", [(0, 0), (1, 1)])
def test_sample_scale_and_parent_motion(frame, scale):
    _, part = _cuff()
    points, labels = mesh_pose.deform(part, mesh_pose.transforms(_clip(), frame))
    assert np.allclose(points, part.arrays()[0] * scale + [frame + 1, 0, 0])
    assert labels[0] == "joint0" and labels[-1] == "joint1"


@pytest.mark.parametrize(
    "problem", ["missing", "parent", "index", "weight", "nan", "static"]
)
def test_invalid_rig_cannot_pass_silently(problem):
    _, part = _cuff()
    local = mesh_pose.transforms(_clip(), 1)
    if problem == "missing":
        del local["joint1"]
    elif problem == "parent":
        part.shape.child("skeleton").children[1].props["pa"] = ("i", [1])
    elif problem in ("weight", "index"):
        key = "ix" if problem == "index" else "w"
        kind, values = part.mesh.child("skin").props[key]
        bad = values.copy()
        bad[0] = 99
        part.mesh.child("skin").props[key] = (kind, bad)
    elif problem == "nan":
        local["joint1"][0, 0] = np.nan
    else:
        part.shape.children.remove(part.shape.child("skeleton"))
    with pytest.raises(ValueError):
        mesh_pose.deform(part, local)


def test_clip_joint_names_and_head_alias():
    clip = _clip()
    clip.children[0].children[1].name = "joint0"
    with pytest.raises(ValueError, match="duplicate"):
        mesh_pose.transforms(clip, 1)
    _, part = _cuff()
    part.shape.child("skeleton").children[1].name = "back_mid_head"
    local = mesh_pose.transforms(_clip(), 1)
    local["head"] = local.pop("joint1")
    assert mesh_pose.deform(part, local)[1][-1] == "back_mid_head"


@pytest.mark.parametrize("split", [True, False])
def test_uv_seam_only_flags_if_the_two_corners_pull_apart(split):
    rest = np.array([[0.0, 0, 0], [0, 1, 0], [1, 1, 0], [0, 1, 0], [2, 1, 0]])
    posed = rest.copy()
    if split:
        posed[3, 1] = 5
    report = mesh_pose.strain(
        rest,
        posed,
        np.array([[0, 1, 2], [2, 3, 4]]),
        np.array(["arm", "hand", "hand", "socket", "hand"]),
    )
    assert report["separated_corners"] == int(split)
    assert report["worst_pair"] == (["socket", "hand"] if split else [])
    assert bool(report["distorted_face_edges"]) == split


def test_background_and_detached_regions_have_source_coordinates():
    mask = np.zeros((16, 16), bool)
    mask[2:8, 1:7] = True
    mask[10:12, 11:14] = True
    mask[15, 3:12] = True
    back = np.zeros_like(mask)
    back[10, 12] = True
    assert mesh_pose.regions(mesh_pose.islands(mask), back, [10, 20, 42, 52], 2) == [
        {"samples": 6, "box": [32, 40, 38, 44], "backface_only": 1}
    ]
    assert not mesh_pose.islands(back).any()
    with pytest.raises(ValueError, match="crop"):
        mesh_pose.rays({}, None, [0, 0, 500, 1025])


def test_pose_cli_preserves_inherited_hole_and_reports_cut_without_blocking(
    tmp_path, monkeypatch, capsys
):
    root, _ = _cuff()
    clip = tmp_path / "sample.anim"
    clip.write_bytes(pdx_mesh.write(_clip()))
    paths = []
    for name in ("source", "cut", "fixed"):
        path = tmp_path / (name + ".mesh")
        path.write_bytes(pdx_mesh.write(root))
        paths.append(str(path))
    masks = []
    for i in range(3):
        mask = np.ones((12, 12), bool)
        mask[:, 0] = False
        mask[:4, 5] = False
        if i != 2:
            mask[6:8, 3:6] = False
        if i == 1:
            mask[4:6, 3:6] = False
        masks.append(mask)

    def fake_visible(points, faces, camera):
        assert camera[-1] == 4
        mask = masks.pop(0)
        return mask, ~mask

    monkeypatch.setattr(mesh_pose, "visible", fake_visible)
    assert optimise_models.main(["pose", str(clip), "0", *paths]) == 0
    source, cut, fixed = json.loads(capsys.readouterr().out)["meshes"]
    assert source["enclosed_background"][0]["samples"] == 6
    assert cut["loss_regions"][0]["backface_only"] == 6
    assert fixed["gained"] == 6 and fixed["enclosed_background"] == []
    with pytest.raises(SystemExit, match="outside"):
        optimise_models.main(["pose", str(clip), "2", paths[0]])


def test_actual_ray_distinguishes_backface_from_missing_surface():
    pytest.importorskip("embreex")
    pytest.importorskip("trimesh")
    points = np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0]])
    camera = (
        np.array([[0.2, -1.0, 0.2], [2.0, -1.0, 0.1]]),
        np.array([0.0, 1.0, 0.0]),
        (1, 2),
        1,
    )
    for face, expected in [([0, 1, 2], True), ([2, 1, 0], False)]:
        seen, back = mesh_pose.visible(points, np.array([face]), camera)
        assert seen.tolist() == [[expected, False]]
        assert back.tolist() == [[not expected, False]]
