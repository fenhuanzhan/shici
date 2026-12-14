"""Package Shici cleanly with PyInstaller and ensure Windows Medium integrity.

Why this exists:
Windows folders carrying a ``Low Mandatory Level`` ACL (inherited into newly
built executables) block PySide6 GUI DLL initialization with 0xC0000142.
This helper defaults to ``%LOCALAPPDATA%/ShiciDist`` (normal Medium integrity)
and resets ``icacls /setintegritylevel (OI)(CI)M`` on the output bundle so
``拾词.exe`` launches cleanly and works smoothly with launch-at-startup.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DIST = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "ShiciDist"


def ensure_medium_integrity(target: Path) -> tuple[bool, str]:
    """Reset Windows Mandatory Integrity Level on *target* recursively to Medium."""
    if not target.exists():
        return False, f"目录不存在：{target}"
    if os.name != "nt":
        return True, "non-Windows"
    proc = subprocess.run(
        ["icacls", str(target), "/setintegritylevel", "(OI)(CI)M", "/T"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    output = (proc.stdout or proc.stderr or "").strip()
    return proc.returncode == 0, output


def build_exe(dist_dir: Path, *, work_dir: Path | None = None, verify: bool = False) -> int:
    dist_dir = dist_dir.resolve()
    dist_dir.mkdir(parents=True, exist_ok=True)
    ensure_medium_integrity(dist_dir)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--distpath",
        str(dist_dir),
    ]
    if work_dir:
        cmd.extend(["--workpath", str(work_dir.resolve())])
    cmd.append(str(ROOT / "拾词.spec"))

    proc = subprocess.run(cmd, cwd=str(ROOT))
    if proc.returncode != 0:
        return proc.returncode

    bundle = dist_dir / "拾词"
    ok, msg = ensure_medium_integrity(bundle)
    print(f"[icacls medium integrity] ok={ok} {msg[:160]}")

    exe_path = bundle / "拾词.exe"
    if verify and exe_path.is_file():
        probe = subprocess.run([str(exe_path), "--startup"], timeout=8)
        print(f"[verify startup] code={probe.returncode}")
    print(f"Built bundle: {exe_path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Package 拾词 into a Windows Medium-integrity .exe bundle.")
    parser.add_argument("--out", type=Path, default=DEFAULT_DIST, help="Output dist directory (default: %%LOCALAPPDATA%%\\ShiciDist)")
    parser.add_argument("--work", type=Path, default=None, help="Optional PyInstaller work directory")
    parser.add_argument("--verify", action="store_true", help="Quickly launch the packaged exe to verify init")
    args = parser.parse_args()
    return build_exe(args.out, work_dir=args.work, verify=args.verify)


if __name__ == "__main__":
    raise SystemExit(main())
