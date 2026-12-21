#!/usr/bin/env python3
"""Copy the four CI workflow files into .github/workflows.

The GitHub token used to push must have the `workflow` scope. A token with only
`repo` scope is rejected by GitHub with:
  refusing to allow a Personal Access Token to create or update workflow
  ... without `workflow` scope
This script does not authenticate or push; it only stages the files locally.
"""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    src = root / "ci_workflows"
    dst = root / ".github" / "workflows"
    files = sorted(src.glob("*.yml"))
    if not files:
        raise SystemExit("no workflow files in " + str(src))
    if args.check:
        for f in files:
            print(f.name, "OK" if f.is_file() else "MISSING", f.stat().st_size if f.is_file() else 0)
        return 0
    dst.mkdir(parents=True, exist_ok=True)
    for f in files:
        shutil.copyfile(f, dst / f.name)
        print("copied", f.name)
    print("now run: git add .github/workflows && git commit && git push")
    print("requires a GitHub token with workflow scope")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
