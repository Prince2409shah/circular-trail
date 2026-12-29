"""Pack everything the server needs into one file, to be copied there (see docs/DEPLOYMENT.md).

uv run python deploy/pack.py      # makes data/server.tgz

Takes the files that git knows, plus the saved RBI pages. So .env, keys and logs stay here.
"""

import io
import subprocess
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/server.tgz"
UNIX = {".sh", ".yml", ""}  # no Windows line ends in these: Linux cannot run such a script


def main() -> None:
    listed = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
    ).stdout
    names = [n for n in listed.decode().split("\0") if n]
    pages = sorted(f for f in (ROOT / "data/raw").rglob("*") if f.is_file())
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
