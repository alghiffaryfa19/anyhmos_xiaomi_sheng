#!/usr/bin/env python3
"""Shallow-fetch pinned upstream repositories listed in external/upstream-sources.json."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "external" / "upstream-sources.json"


def fetch_repo(origin: str, commit: str, dest: Path) -> None:
    if (dest / ".git").is_dir():
        head = subprocess.run(
            ["git", "-C", str(dest), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
        )
        if head.returncode == 0 and head.stdout.strip() == commit:
            print(f"[skip] {dest.name} already at {commit[:12]}")
            return
    dest.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "-C", str(dest), "init", "-q"], check=True)
    remote = subprocess.run(
        ["git", "-C", str(dest), "remote", "get-url", "origin"],
        capture_output=True,
        text=True,
    )
    if remote.returncode == 0:
        subprocess.run(["git", "-C", str(dest), "remote", "set-url", "origin", origin], check=True)
    else:
        subprocess.run(["git", "-C", str(dest), "remote", "add", "origin", origin], check=True)
    print(f"[fetch] {dest.name} <- {origin} @ {commit[:12]}")
    subprocess.run(
        ["git", "-C", str(dest), "fetch", "--depth=1", "origin", commit],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(dest), "checkout", "-q", "--detach", "FETCH_HEAD"],
        check=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, required=True, help="Output directory for cloned repos")
    parser.add_argument(
        "--names",
        nargs="+",
        required=True,
        help="Short repo names (without 'source--' prefix, e.g. drivers_hdf_core mesa3d)",
    )
    args = parser.parse_args()

    entries = json.loads(MANIFEST.read_text(encoding="utf-8"))
    by_short: dict[str, dict] = {}
    for item in entries:
        name = item["name"]
        short = name.split("--", 1)[1] if "--" in name else name
        by_short[short] = item

    missing = [n for n in args.names if n not in by_short]
    if missing:
        raise SystemExit(f"Unknown upstream repo name(s): {', '.join(missing)}")

    args.dest.mkdir(parents=True, exist_ok=True)
    for short in args.names:
        item = by_short[short]
        fetch_repo(item["origin"], item["commit"], args.dest / short)


if __name__ == "__main__":
    main()
