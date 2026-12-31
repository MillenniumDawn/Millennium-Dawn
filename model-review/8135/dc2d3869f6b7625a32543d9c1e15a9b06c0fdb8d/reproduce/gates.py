from build import *
from bind import entities
from concurrent.futures import ThreadPoolExecutor

out = Path(sys.argv[1])
tool = "tools/assets/optimise_models.py"


def cmd(name, *args):
    output = out / (name + ".json")
    with output.open("w") as stdout:
        r = subprocess.run([sys.executable, tool, *map(str, args)], stdout=stdout)
    expected = int(name.endswith("-exact") or "UScongress_destroyed" in name)
    assert r.returncode == expected, (name, r.returncode)
    report = json.loads(output.read_text())
    if "UScongress_destroyed" in name:
        assert (
            len(report["issues"]) == 1
            and report["issues"][0]["name"] == "attack"
            and not report["stale_inputs"]
        )
    print(name, r.returncode, flush=True)


def test(ent):
    for side in ["before", "after"]:
        f = out / side / (ent + ".json")
        cmd(f"{side}-{ent}-coverage", "coverage", f, "--require-complete")
        cmd(
            f"{side}-{ent}-pose",
            "pose",
            "--bindings",
            f,
            "--all-assigned",
            "--require-complete",
        )


def check(ent):
    left, right = [out / side / (ent + ".json") for side in ["before", "after"]]
    src = Path(json.loads(left.read_text())["variants"][0]["mesh"]["path"])
    dst = Path(json.loads(right.read_text())["variants"][0]["mesh"]["path"])
    old = out / "original" / src
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_bytes(git(src))
    if src.name == "capitol.mesh":
        (old.parent / ROOF.name).write_bytes(git(ROOF))
    cmd(
        f"{src.stem}-check",
        "check",
        old,
        dst,
        "--json",
        "--preserve-charts",
        "--components",
        "--contacts",
        "--cache-sweep",
        "8,16,24,32,64,128,256",
        "--texture-diff",
        "--bindings",
        left,
        right,
    )
    if src in TOWERS:
        cmd(f"{src.stem}-exact", "check", old, dst, "--json", "--exact-dedup")


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(check, entities[:10:2]))
        list(pool.map(test, entities[:10]))
