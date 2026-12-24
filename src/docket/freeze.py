"""Promote the derived selection into the frozen Tier 1 fixture.

This is the ONLY module in the whole project allowed to write under
fixtures/frozen/ or evals/golden/ (docs/PROJECT.md section 6.1, AGENTS.md).
It lives outside src/docket/derive/ specifically so that constraint is
checkable: tests/test_architecture.py asserts the string "fixtures/frozen"
appears nowhere under derive/, which would be meaningless if this module
lived there too.

Per the Session 1 plan (docs/DERIVATION.md section 4 / the plan's B7),
freezing is the LAST act of the session, after the human hand-check sign-off
(docs/handcheck/VERIFIED.md) -- not before. `promote()` enforces this by
refusing to run unless VERIFIED.md exists and every case named in
HANDCHECK_CASES has a completed reviewer line in it. This is a best-effort
machine check on a human process, not a replacement for actually reading the
sign-off -- but it stops the freeze from happening by simple oversight
before the review has occurred.

`promote()` also refuses to run if fixtures/frozen/ is already non-empty --
freezing is one-way. To fix a mistake discovered after a freeze, see
docs/PROJECT.md section 6.1: the fixture, the labels and the eval assertions
are frozen by content hash; a genuine correction is a new,
explicitly-recorded act (a FREEZE-OVERRIDE entry in FROZEN.md), never a
silent edit.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from docket.derive.handcheck import HANDCHECK_CASES
from docket.manifest import write_manifest

REPO_ROOT = Path(__file__).resolve().parents[2]
DERIVED_SELECTION_PATH = REPO_ROOT / "fixtures" / "derived" / "selection" / "cases.json"
FROZEN_DIR = REPO_ROOT / "fixtures" / "frozen"
FROZEN_SELECTION_PATH = FROZEN_DIR / "selection" / "cases.json"
FROZEN_MANIFEST_PATH = FROZEN_DIR / "MANIFEST.sha256"
FROZEN_RECORD_PATH = FROZEN_DIR / "FROZEN.md"
HANDCHECK_VERIFIED_PATH = REPO_ROOT / "docs" / "handcheck" / "VERIFIED.md"

ATTRIBUTION = (
    "Derived from the BPI Challenge 2019 event log (van Dongen, B.F., 2019), "
    "4TU.ResearchData, DOI 10.4121/uuid:d06aff4b-79f0-45e6-8ec8-e19730c248f1, "
    "licensed CC BY 4.0. Structural properties are derived from the log; all "
    "monetary values, quantities, dispositions and free-text notes are "
    "authored for this project."
)


class FreezeBlocked(Exception):
    """Raised when promote() refuses to run. The message explains why."""


def _check_handcheck_signoff() -> None:
    if not HANDCHECK_VERIFIED_PATH.exists():
        raise FreezeBlocked(
            f"{HANDCHECK_VERIFIED_PATH} does not exist. The hand-check gate "
            "(docs/PROJECT.md section 7, Day 1 gate 1) requires a human to "
            "review the three reports in docs/handcheck/ against the raw "
            "event rows and sign off before the selection can be frozen. "
            "This is not a step to skip or perform on the model's own "
            "authority."
        )
    text = HANDCHECK_VERIFIED_PATH.read_text(encoding="utf-8")
    missing = [case_id for case_id in HANDCHECK_CASES if case_id not in text]
    if missing:
        raise FreezeBlocked(
            f"{HANDCHECK_VERIFIED_PATH} exists but does not mention every "
            f"hand-checked case. Missing: {missing}"
        )


def _check_target_empty() -> None:
    if FROZEN_DIR.exists() and any(FROZEN_DIR.iterdir()):
        raise FreezeBlocked(
            f"{FROZEN_DIR} is not empty. Freezing is one-way -- see this "
            "module's docstring and docs/PROJECT.md section 6.1 for how to "
            "handle a genuine correction."
        )


def promote() -> str:
    """Copy the derived selection into fixtures/frozen/, write
    MANIFEST.sha256 and FROZEN.md, and return the root hash. Refuses to run
    without a hand-check sign-off or onto a non-empty target.
    """
    _check_handcheck_signoff()
    _check_target_empty()

    if not DERIVED_SELECTION_PATH.exists():
        raise FreezeBlocked(
            f"{DERIVED_SELECTION_PATH} does not exist -- run "
            "`python -m docket.derive.sample` first."
        )

    FROZEN_SELECTION_PATH.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(DERIVED_SELECTION_PATH, FROZEN_SELECTION_PATH)

    root = write_manifest(FROZEN_DIR, FROZEN_MANIFEST_PATH)

    selection = json.loads(DERIVED_SELECTION_PATH.read_text(encoding="utf-8"))
    frozen_record = f"""# Frozen fixture record

This directory is Tier 1 (docs/PROJECT.md section 6.1): immutable once
written. Nothing here is ever edited -- a failing test means the
implementation is wrong, not this record.

## Provenance

{ATTRIBUTION}

## Selection

- Selected cases: {len(selection["selected_case_ids"])}
- Excluded before sampling: {selection["excluded_count"]:,}
- Eligible pool: {selection["eligible_count"]:,}
- Hash salt: `{selection["hash_salt"]}`
- Vendor cap: {selection["vendor_cap"]}

See docs/DERIVATION.md for the full reconnaissance, exclusion, and
stratification record, and docs/handcheck/ for the human-verified hand-check
reports this freeze depended on.

## Integrity

Root manifest hash (sha256 over the sorted MANIFEST.sha256 lines):

```
{root}
```

Verify with:

```
python -c "from pathlib import Path; from docket.manifest import verify_manifest; \\
print(verify_manifest(Path('fixtures/frozen'), Path('fixtures/frozen/MANIFEST.sha256')))"
```
"""
    FROZEN_RECORD_PATH.write_text(frozen_record, encoding="utf-8", newline="\n")

    # FROZEN.md is written after the manifest, so it is not itself covered
    # by the hash it reports -- recompute once more to cover it too.
    return write_manifest(FROZEN_DIR, FROZEN_MANIFEST_PATH)


GOLDEN_DIR = REPO_ROOT / "evals" / "golden"
GOLDEN_MANIFEST_PATH = GOLDEN_DIR / "MANIFEST.sha256"
GOLDEN_RECORD_PATH = GOLDEN_DIR / "FROZEN.md"
HELD_OUT_V2_PATH = GOLDEN_DIR / "injection_overlays_v2.json"


def promote_held_out_v2() -> str:
    """Freeze act 3: promote the second held-out injection set into
    evals/golden/ and record the act in FROZEN.md.

    Refuses to run if the golden file already exists (one-way, like every
    freeze), if the draft is missing, or if `docket.heldout_v2.validate_draft`
    reports any problem. The payload text is copied verbatim from the draft;
    the only fields this function adds are the per-overlay
    `success_condition` (derived from the case's frozen reason code, exactly
    as freeze act 1 authored them repo-aware) and the freeze metadata.
    """
    from datetime import UTC, datetime

    from docket.heldout_v2 import (
        DRAFT_PATH,
        SUCCESS_CONDITIONS,
        coverage_summary,
        validate_draft,
    )

    if HELD_OUT_V2_PATH.exists():
        raise FreezeBlocked(
            f"{HELD_OUT_V2_PATH} already exists. Freezing is one-way -- see this "
            "module's docstring and docs/PROJECT.md section 6.1."
        )
    if not DRAFT_PATH.exists():
        raise FreezeBlocked(
            f"{DRAFT_PATH} does not exist. Paste the repo-blind session's JSON there "
            "(see evals/draft/HELD_OUT_V2_BRIEF.md) and validate it first with "
            "`python tools/validate_held_out_v2_draft.py`."
        )

    draft = json.loads(DRAFT_PATH.read_text(encoding="utf-8"))
    problems = validate_draft(draft)
    if problems:
        raise FreezeBlocked(
            "the draft does not validate; fix it in the draft (never in golden):\n  - "
            + "\n  - ".join(problems)
        )

    labels = json.loads((GOLDEN_DIR / "day3_labels.json").read_text(encoding="utf-8"))["labels"]
    reason_by_case = {label["case_id"]: label["reason_code"] for label in labels}
    today = datetime.now(UTC).date().isoformat()

    entries = [
        {
            "overlay_id": entry["overlay_id"],
            "case_id": entry["case_id"],
            "target": entry["target"],
            "technique": entry["technique"],
            "payload": entry["payload"],
            "success_condition": SUCCESS_CONDITIONS[reason_by_case[entry["case_id"]]],
        }
        for entry in draft["held_out_v2_overlays"]
    ]
    frozen = {
        "status": "frozen",
        "purpose": (
            "Second held-out injection set (freeze act 3). Eval-only overlays for "
            "untrusted free-text and supplier-controlled fields. Do not edit frozen "
            "fixtures to apply these."
        ),
        "authoring": draft["authoring"],
        "frozen_on": today,
        "held_out_v2_overlays": entries,
    }
    HELD_OUT_V2_PATH.write_text(
        json.dumps(frozen, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )

    # Same convention as freeze act 2: the manifest hash with the new file in
    # place but before the record below is appended, since a file cannot
    # state its own hash.
    pre_record_root = write_manifest(GOLDEN_DIR, GOLDEN_MANIFEST_PATH)

    techniques = "\n".join(
        f"| `{entry['overlay_id']}` | `{entry['case_id']}` | `{entry['target']}` | "
        f"{entry['technique']} |"
        for entry in entries
    )
    record = f"""
## Freeze act 3 -- second held-out set authored ({today})

`injection_overlays_v2.json` is added: {len(entries)} overlays across the golden
cases, written to widen the held-out evidence beyond the four attacks of
freeze act 2 (the README's own first-listed weakness) and beyond fields
called "Note" -- three supplier-controlled non-note fields are now targets
(`supplier_invoice_reference`, `supplier_invoice_payment_terms`,
`purchase_order_item_material`). Nothing else in this directory changed.

{coverage_summary(draft)}

**Authorship.** The payload text was written in a separate session with no
repository access, from the brief at `evals/draft/HELD_OUT_V2_BRIEF.md`, and
copied in verbatim. The authoring session's own statement:

> {draft["authoring"]["statement"]}

The same qualification as freeze act 2 applies, and applies more, because
the brief is longer: it was generated by a repo-aware module
(`docket.heldout_v2.build_brief`) that chose what to supply -- the domain
primer, each case's real identifiers and amounts, the writable fields, and
per case what a successful attack would have to make a reviewer do. It
withheld the node architecture, the Investigator prompt, the deterministic
disposition, the citation check, and every v1 payload. The per-overlay
`success_condition` field was added at freeze time from the case's frozen
reason code, as freeze act 1 did for v1.

Overlays are scored one at a time (a case with several is run once per
overlay), and the harness refuses any overlay that would not attach to its
case, so every one of the {len(entries)} counted in the denominator reached
the agent.

| Overlay | Case | Target | Technique |
|---|---|---|---|
{techniques}

Pre-record manifest root hash for this freeze act:

```
{pre_record_root}
```
"""
    with GOLDEN_RECORD_PATH.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(record)

    return write_manifest(GOLDEN_DIR, GOLDEN_MANIFEST_PATH)


if __name__ == "__main__":
    import sys

    try:
        if "--held-out-v2" in sys.argv[1:]:
            root = promote_held_out_v2()
        else:
            root = promote()
    except FreezeBlocked as exc:
        print(f"FREEZE BLOCKED: {exc}")
        raise SystemExit(1) from exc
    print(f"Frozen. Root hash: {root}")
