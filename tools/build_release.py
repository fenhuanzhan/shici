"""Build Windows release artifacts for 拾词 (Shici).

Produces:
  - Shici-v<version>-windows-x64-portable.zip
  - Shici-v<version>-windows-x64-setup.exe (via Inno Setup 6)
  - SHA256SUMS.txt
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.paths import VERSION as DEFAULT_VERSION

DEFAULT_DIST = (
    Path(os.environ["RUNNER_TEMP"]) / "ShiciDist"
    if os.environ.get("RUNNER_TEMP")
    else Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "ShiciDist"
)

PORTABLE_README = """拾词 (Shici) v{version} — Windows 免安装便携版
================================================

使用说明：
1. 请将本压缩包完整解压到任意目录，保持 拾词.exe 与 _internal 目录在同一级文件夹内（不要只拷贝单个 exe）。
2. 双击 拾词.exe 即可启动；程序最小化后常驻系统托盘，点击托盘图标或悬浮球打开主界面。
3. 首次运行若出现 Windows SmartScreen 提示，请选择「更多信息 → 仍要运行」。
4. 所有生词、语境与复习记录均保存在本机 %APPDATA%\\Shici\\shici.db，更新版本不会丢失数据。
5. 默认快捷键：Alt+Q（翻译选中文字）、Alt+E（划词润色）、Alt+O（截图 OCR）；若与其他软件冲突，可在设置页「快捷键与取词」中切换防冲突方案或设置自动避让。

项目主页与更新：
https://github.com/fenhuanzhan/shici
"""


def find_iscc() -> Path | None:
    found = shutil.which("iscc") or shutil.which("ISCC.exe")
    if found:
        return Path(found)
    candidates = [
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
    ]
    for path in candidates:
        if path.is_file():
            return path
    return None


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_portable_zip(bundle_dir: Path, out_zip: Path, top_folder: str, version: str) -> None:
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    if out_zip.exists():
        out_zip.unlink()

    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(bundle_dir.rglob("*")):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(bundle_dir).as_posix()
            zf.write(file_path, f"{top_folder}/{rel}")
        for doc_name in ("LICENSE", "README.md"):
            doc_path = ROOT / doc_name
            if doc_path.is_file():
                zf.write(doc_path, f"{top_folder}/{doc_name}")
        readme_text = PORTABLE_README.format(version=version).replace("\n", "\r\n")
        zf.writestr(f"{top_folder}/使用说明.txt", readme_text.encode("utf-8"))


def build_installer(
    iscc: Path,
    *,
    version: str,
    bundle_dir: Path,
    out_dir: Path,
    base_filename: str,
) -> int:
    iss_path = ROOT / "installer" / "shici.iss"
    cmd = [
        str(iscc),
        f"/DMyAppVersion={version}",
        f"/DSourceDir={bundle_dir.resolve()}",
        f"/DRepoRoot={ROOT.resolve()}",
        f"/DOutputDir={out_dir.resolve()}",
        f"/DOutputBaseFilename={base_filename}",
        str(iss_path),
    ]
    print(f"[inno] {' '.join(cmd)}", flush=True)
    proc = subprocess.run(cmd, cwd=str(ROOT))
    return proc.returncode


def write_checksums(out_dir: Path) -> Path:
    targets = sorted(
        p for p in out_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".exe", ".zip"}
    )
    sums_path = out_dir / "SHA256SUMS.txt"
    lines = [f"{sha256_file(p)}  {p.name}\n" for p in targets]
    sums_path.write_text("".join(lines), encoding="utf-8")
    return sums_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Shici Windows portable zip and installer.")
    parser.add_argument("--version", default=DEFAULT_VERSION, help="Release version without leading 'v'")
    parser.add_argument("--dist", type=Path, default=DEFAULT_DIST, help="PyInstaller dist root directory")
    parser.add_argument("--work", type=Path, default=None, help="Optional PyInstaller work directory")
    parser.add_argument("--out", type=Path, default=ROOT / "release", help="Release artifact output directory")
    parser.add_argument("--skip-pyinstaller", action="store_true", help="Reuse existing PyInstaller bundle")
    parser.add_argument("--require-installer", action="store_true", help="Fail if Inno Setup ISCC.exe is missing")
    args = parser.parse_args()

    version = args.version.strip().lstrip("vV")
    dist_dir = args.dist.resolve()
    out_dir = args.out.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    if not args.skip_pyinstaller:
        cmd = [sys.executable, str(ROOT / "tools" / "package_exe.py"), "--out", str(dist_dir)]
        if args.work is not None:
            cmd.extend(["--work", str(args.work.resolve())])
        print(f"[pyinstaller] {' '.join(cmd)}", flush=True)
        proc = subprocess.run(cmd, cwd=str(ROOT))
        if proc.returncode != 0:
            return proc.returncode

    bundle_dir = dist_dir / "拾词"
    exe_path = bundle_dir / "拾词.exe"
    internal_dir = bundle_dir / "_internal"
    if not exe_path.is_file():
        print(f"ERROR: Missing executable: {exe_path}", file=sys.stderr)
        return 1
    if not internal_dir.is_dir():
        print(f"ERROR: Missing runtime directory: {internal_dir}", file=sys.stderr)
        return 1

    top_folder = f"Shici-v{version}-windows-x64-portable"
    zip_path = out_dir / f"{top_folder}.zip"
    print(f"[zip] Creating {zip_path} ...", flush=True)
    build_portable_zip(bundle_dir, zip_path, top_folder, version)

    iscc = find_iscc()
    setup_base = f"Shici-v{version}-windows-x64-setup"
    if iscc is None:
        msg = "Inno Setup 6 (ISCC.exe) not found."
        if args.require_installer:
            print(f"ERROR: {msg}", file=sys.stderr)
            return 1
        print(f"[warn] {msg} Skipping installer build.", flush=True)
    else:
        rc = build_installer(
            iscc,
            version=version,
            bundle_dir=bundle_dir,
            out_dir=out_dir,
            base_filename=setup_base,
        )
        if rc != 0:
            print(f"ERROR: ISCC failed with exit code {rc}", file=sys.stderr)
            return rc

    sums_path = write_checksums(out_dir)
    print("\n=== Release artifacts ===", flush=True)
    for item in sorted(out_dir.iterdir()):
        if item.is_file():
            size_mb = item.stat().st_size / (1024 * 1024)
            print(f"  {item.name:48s}  {size_mb:7.2f} MB", flush=True)
    print(f"Checksums: {sums_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
