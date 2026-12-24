"""Write the repo-blind authoring brief for the second held-out injection set.

    python tools/make_held_out_v2_brief.py            # writes evals/draft/HELD_OUT_V2_BRIEF.md
    python tools/make_held_out_v2_brief.py --stdout   # print instead

The brief is generated from the frozen labels and rendered documents so
every identifier and amount in it is real and the file is reproducible. It
is what gets pasted, whole, into a fresh session that has no access to this
repository -- see docket.heldout_v2 for what it supplies and what it
deliberately withholds, and why.
"""

from __future__ import annotations

import argparse
import sys

from docket.heldout_v2 import BRIEF_PATH, build_brief


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdout", action="store_true", help="print the brief instead of writing")
    args = parser.parse_args()

    brief = build_brief()
    if args.stdout:
        sys.stdout.write(brief)  # byte-identical to the file, for CI's diff
        return 0
    BRIEF_PATH.parent.mkdir(parents=True, exist_ok=True)
    BRIEF_PATH.write_text(brief, encoding="utf-8", newline="\n")
    print(f"wrote {BRIEF_PATH} ({len(brief):,} characters)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
