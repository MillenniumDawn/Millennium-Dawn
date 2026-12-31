from pack import *
import subprocess


def check(path):
    p = Path(path)
    B = D / "after" / p.name
    A = D / "before" / p.name
    out = subprocess.run(
        [
            sys.executable,
            "tools/assets/optimise_models.py",
            "check",
            str(A),
            str(B),
            "--json",
            "--cache-sweep",
            "8,16,32,64,128,256",
            "--skin-seams",
        ],
        capture_output=True,
        text=True,
    )
    (D / "checks" / (p.stem + ".json")).write_text(out.stdout or out.stderr)
    print(path, out.returncode, out.stderr[:150], flush=True)
    out.check_returncode()


if __name__ == "__main__":
    (D / "checks").mkdir(exist_ok=True)
    with ProcessPoolExecutor(2) as pool:
        list(pool.map(check, paths))
