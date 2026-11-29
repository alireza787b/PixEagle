from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

FORBIDDEN_NAMES = {
    "manifest.json",
    "config.yaml",
    "credentials.json",
    "initial-credentials.json",
}
FORBIDDEN_SUFFIXES = (".img", ".xz", ".gz", ".sha256", ".tlog", ".ulg")
ALLOWED_RELEASE_SUFFIXES = (".tar.gz", ".zip")


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(4 * 1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def audit_tree(root: str | Path) -> int:
    folder = Path(root)
    if not folder.is_dir():
        raise ValueError(f"Not a directory: {folder}")
    violations: list[str] = []
    inspected = 0
    for item in folder.rglob("*"):
        if not item.is_file():
            continue
        inspected += 1
        name = item.name.lower()
        if name.startswith("sha256sums"):
            continue
        if name.startswith("pixeagle-sd-cloner-") and name.endswith(ALLOWED_RELEASE_SUFFIXES):
            continue
        if name in FORBIDDEN_NAMES or any(name.endswith(suffix) for suffix in FORBIDDEN_SUFFIXES):
            violations.append(str(item))
    if violations:
        joined = "\n".join(violations[:20])
        raise ValueError(f"Private-image or backup artifacts found in release tree:\n{joined}")
    return inspected


def write_checksums(root: str | Path, output_name: str) -> Path:
    folder = Path(root)
    if not folder.is_dir():
        raise ValueError(f"Not a directory: {folder}")
    files = sorted(
        path for path in folder.iterdir()
        if path.is_file() and not path.name.lower().startswith("sha256sums")
    )
    if not files:
        raise ValueError(f"No release files found in {folder}")
    output = folder / output_name
    lines = [f"{digest(path)}  {path.name}\n" for path in files]
    output.write_text("".join(lines), encoding="utf-8")
    return output


def combine_checksums(root: str | Path, output_name: str) -> Path:
    folder = Path(root)
    lines: set[str] = set()
    for source in sorted(folder.glob("SHA256SUMS-*.txt")):
        for line in source.read_text(encoding="utf-8").splitlines():
            if line.strip():
                lines.add(line.strip())
    if not lines:
        raise ValueError(f"No per-platform checksum files found in {folder}")
    output = folder / output_name
    output.write_text("\n".join(sorted(lines)) + "\n", encoding="utf-8")
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SD cloner release hygiene and checksum helper")
    commands = parser.add_subparsers(dest="command", required=True)

    audit = commands.add_parser("audit", help="Refuse private image/backup artifacts")
    audit.add_argument("path")

    checksums = commands.add_parser("checksums", help="Write SHA-256 sidecar for a release folder")
    checksums.add_argument("path")
    checksums.add_argument("output")

    combine = commands.add_parser("combine", help="Combine per-platform checksum files")
    combine.add_argument("path")
    combine.add_argument("output")

    args = parser.parse_args(argv)
    try:
        if args.command == "audit":
            count = audit_tree(args.path)
            print(f"Release hygiene OK: {count} files inspected")
        elif args.command == "checksums":
            output = write_checksums(args.path, args.output)
            print(f"Checksums written: {output}")
        elif args.command == "combine":
            output = combine_checksums(args.path, args.output)
            print(f"Combined checksums written: {output}")
    except (ValueError, OSError) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
