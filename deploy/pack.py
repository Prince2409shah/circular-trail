"""Pack everything that hosting needs into one file, to be copied there (see docs/DEPLOYMENT.md).

uv run python deploy/pack.py      # makes data/server.tgz

Takes the files that git knows except docs/, plus the saved RBI pages and the search index. So .env,
keys, logs and the private learning notes stay here.
"""

import io
import subprocess
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/server.tgz"
INDEX = "data/index"  # made by: python -m circulartrail.retrieval.cli export
UNIX = {".sh", ".yml", ""}  # no Windows line ends in these: Linux cannot run such a script


def main() -> None:
    listed = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
    ).stdout
    names = [n for n in listed.decode().split("\0") if n and not n.startswith("docs/")]
    if not (ROOT / INDEX / "meta.json").is_file():
        raise SystemExit(f"No search index in {INDEX}. Make it first, see docs/DEPLOYMENT.md.")
    folders = (ROOT / "data/raw", ROOT / INDEX)
    pages = sorted(f for d in folders for f in d.rglob("*") if f.is_file() and f.name != ".lock")
    names += [f.relative_to(ROOT).as_posix() for f in pages]
    with tarfile.open(OUT, "w:gz") as tar:
        for name in names:
            content = (ROOT / name).read_bytes()
            if Path(name).suffix in UNIX:
                content = content.replace(b"\r\n", b"\n")
            info = tarfile.TarInfo(f"circulartrail/{name}")
            info.size, info.mode = len(content), 0o644
            tar.addfile(info, io.BytesIO(content))
    print(f"{OUT.relative_to(ROOT)}: {len(names)} files, {OUT.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
