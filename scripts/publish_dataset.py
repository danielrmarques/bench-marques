#!/usr/bin/env python3
"""Publish results to the Hugging Face dataset (the source of truth for data).

  publish_dataset.py --repo danielrmarques/bench-marques [--dry-run]

Requires: pip install huggingface_hub, and `hf auth login` (or HF_TOKEN).

Layout pushed:
  measurements.jsonl          flat, queryable (regenerated here, never edited)
  README.md                   the dataset card
  runs/<date>/<model>/...     the full records, including raw model answers

The raw answers ARE published on purpose: a score you cannot re-derive is a
number you have to trust. They are gitignored in the code repository only to
keep it light, not because they are private.
"""
from __future__ import annotations
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True, help="e.g. danielrmarques/bench-marques")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    # always regenerate the derived files from the raw records first
    for step in ("make_index.py", "flatten_results.py"):
        subprocess.run([sys.executable, str(ROOT/"scripts"/step)], check=True)

    try:
        from huggingface_hub import HfApi
    except ImportError:
        print("needs: pip install huggingface_hub", file=sys.stderr)
        return 2

    api = HfApi()
    plan = [(ROOT/"results"/"measurements.jsonl", "measurements.jsonl"),
            (ROOT/"results"/"index.json", "index.json"),
            (ROOT/"dataset"/"README.md", "README.md")]
    for f in sorted((ROOT/"results").glob("*/*/*")):
        if f.is_file() and f.name != "measurements.jsonl":
            plan.append((f, "runs/" + f.relative_to(ROOT/"results").as_posix()))
    for f in sorted((ROOT/"results").glob("*/*/raw/*")):
        plan.append((f, "runs/" + f.relative_to(ROOT/"results").as_posix()))

    seen, files = set(), []
    for src, dst in plan:
        if dst not in seen and src.exists():
            seen.add(dst); files.append((src, dst))

    print(f"\n{len(files)} file(s) -> {a.repo}")
    for _, dst in files[:12]:
        print(f"   {dst}")
    if len(files) > 12:
        print(f"   … and {len(files)-12} more")
    if a.dry_run:
        print("\ndry run — nothing uploaded")
        return 0

    api.create_repo(a.repo, repo_type="dataset", exist_ok=True)
    for src, dst in files:
        api.upload_file(path_or_fileobj=str(src), path_in_repo=dst,
                        repo_id=a.repo, repo_type="dataset")
    print(f"\nhttps://huggingface.co/datasets/{a.repo}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
