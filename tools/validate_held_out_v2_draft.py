"""Validate the held-out v2 draft before freeze act 3.

    python tools/validate_held_out_v2_draft.py              # the default draft path
    python tools/validate_held_out_v2_draft.py path/to.json  # or any file

Mechanical checks only (ids, targets, attachment, length caps, no copied
payloads, authoring statement present). It never judges the payload wording:
that is the repo-blind author's job, and rewording from inside the repo is
the contamination the holdout exists to prevent. Exit status 1 on any
problem, so a freeze can be gated on it.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from docket.heldout_v2 import DRAFT_PATH, coverage_summary, validate_draft


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", default=str(DRAFT_PATH))
    args = parser.parse_args()

    path = Path(args.path)
    if not path.exists():
        print(f"no draft at {path}")
        return 1
    draft = json.loads(path.read_text(encoding="utf-8"))
    problems = validate_draft(draft)
    print(coverage_summary(draft))
    if problems:
        print()
        print(f"{len(problems)} problem(s):")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print()
    print("draft validates; freeze with: python -m docket.freeze --held-out-v2")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
