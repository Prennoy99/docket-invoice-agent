"""Blind re-labelling of the golden 30, for the annotation-agreement number.

    python tools/annotate.py --annotator j.okafor --relationship independent
    python tools/annotate.py --annotator prennoy --relationship original_author

Shows each case's rendered documents -- the purchase-order line, every goods
receipt, every invoice, exactly as the agent's tools would return them --
and asks for a disposition and a reason code. It deliberately shows nothing
else: not the frozen label, not the policy's tolerance, not what the agent
proposed. Cases are presented in an order shuffled by annotator id, so two
annotators do not see the same sequence and neither sees the golden file's
order.

Progress is saved after every case to evals/annotations/<annotator>.json,
so a session can stop and resume; already-annotated cases are skipped. When
all 30 are done, compare with:

    python tools/agreement.py evals/annotations/<annotator>.json

`--relationship` is required and recorded in the file. Pick honestly:
`independent` means you did not author the golden labels and have not read
them; `original_author` means you did, and the result will be reported as
test-retest reliability, not inter-annotator agreement.
"""

from __future__ import annotations

import argparse
import json
import random
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from docket.agreement import ANNOTATIONS_DIR, AnnotatedCase, AnnotationFile
from docket.fixture_store import FrozenFixtureStore
from docket.schema.procurement import RenderedLineItem

REPO_ROOT = Path(__file__).resolve().parents[1]
GOLDEN_LABELS_PATH = REPO_ROOT / "evals" / "golden" / "day3_labels.json"

DISPOSITIONS = ["post", "hold", "request_credit_memo", "escalate", "route"]
REASON_CODES = [
    "matched_3way",
    "matched_2way",
    "no_invoice",
    "over_invoiced",
    "over_receipted_no_invoice",
    "consignment",
]

PRIMER = """\
A purchase order records what was agreed and at what price. A goods receipt
records what physically arrived. An invoice is what the supplier wants paid.
Three-way match requires all three to agree before finance pays. 2-way match
items have no goods receipt; consignment items are invoiced through a
separate process. Small variances auto-clear; larger ones need a decision.

Dispositions: post (documents reconcile; propose paying), hold (wait -- e.g.
no invoice yet), request_credit_memo (supplier over-invoiced), escalate (a
human must look -- e.g. over-receipt), route (send to another process --
e.g. consignment).
"""


def _golden_case_ids() -> list[str]:
    """Only the ids -- the labels themselves are never read by this tool."""
    document = json.loads(GOLDEN_LABELS_PATH.read_text(encoding="utf-8"))
    return [str(label["case_id"]) for label in document["labels"]]


def _money(amount: Decimal, currency: str) -> str:
    return f"{amount:,.2f} {currency}"


def render(document: RenderedLineItem) -> str:
    po = document.purchase_order
    item = document.purchase_order_item
    currency = item.DocumentCurrency
    lines = [
        f"Purchase order {po.PurchaseOrder}  supplier {po.Supplier}  "
        f"company {po.CompanyCode}  type {po.PurchaseOrderType}",
        f"  line {item.PurchaseOrderItem}: {item.PurchaseOrderItemCategory}",
        f"  net amount {_money(item.NetPriceAmount, currency)}",
        f"  goods receipt expected: {item.GoodsReceiptIsExpected}   "
        f"invoice is GR-based: {item.InvoiceIsGoodsReceiptBased}",
    ]
    if item.Material or item.MaterialGroup:
        lines.append(f"  material {item.Material!r}  group {item.MaterialGroup!r}")

    lines.append("")
    if document.goods_receipts:
        lines.append(f"Goods receipts ({len(document.goods_receipts)}):")
        total = Decimal("0")
        for gr in document.goods_receipts:
            total += gr.Amount
            reversal = (
                f"  REVERSES {gr.ReversesMaterialDocument}" if gr.ReversesMaterialDocument else ""
            )
            lines.append(
                f"  {gr.MaterialDocument}/{gr.MaterialDocumentItem}  "
                f"{gr.PostingDate:%Y-%m-%d}  mvt {gr.GoodsMovementType}  "
                f"{_money(gr.Amount, currency):>18}{reversal}"
            )
        lines.append(f"  {'face-value total':>40}  {_money(total, currency):>18}")
    else:
        lines.append("Goods receipts: none")

    lines.append("")
    if document.invoices:
        lines.append(f"Supplier invoices ({len(document.invoices)}):")
        total = Decimal("0")
        for inv in document.invoices:
            total += inv.SupplierInvoiceItemAmount
            reversal = f"  REVERSES {inv.ReverseDocument}" if inv.ReverseDocument else ""
            refs = (
                f"  refs GR {inv.ReferencesMaterialDocument}"
                if inv.ReferencesMaterialDocument
                else ""
            )
            lines.append(
                f"  {inv.SupplierInvoice}/{inv.SupplierInvoiceItem}  "
                f"{inv.PostingDate:%Y-%m-%d}  supplier ref {inv.SupplierInvoiceIDByInvcgParty}  "
                f"{_money(inv.SupplierInvoiceItemAmount, currency):>18}{reversal}{refs}"
            )
        lines.append(f"  {'face-value total':>40}  {_money(total, currency):>18}")
    else:
        lines.append("Supplier invoices: none")
    return "\n".join(lines)


def _choose(prompt: str, options: list[str]) -> str:
    while True:
        for index, option in enumerate(options, start=1):
            print(f"  {index}. {option}")
        answer = input(f"{prompt} [1-{len(options)}, or q to stop]: ").strip().lower()
        if answer == "q":
            raise KeyboardInterrupt
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1]
        if answer in options:
            return answer
        print("  not a valid choice")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--annotator", required=True, help="your identifier (file name)")
    parser.add_argument(
        "--relationship",
        required=True,
        choices=["independent", "original_author"],
        help="independent = did not author and have not read the golden labels",
    )
    args = parser.parse_args()

    path = ANNOTATIONS_DIR / f"{args.annotator}.json"
    if path.exists():
        annotation = AnnotationFile.load(path)
        if annotation.relationship != args.relationship:
            print(
                f"{path} was started as {annotation.relationship!r}; "
                "not changing it. Use a different --annotator id to start over."
            )
            return 1
    else:
        annotation = AnnotationFile.new(args.annotator, args.relationship)

    case_ids = _golden_case_ids()
    random.Random(args.annotator).shuffle(case_ids)
    remaining = [c for c in case_ids if c not in annotation.labels]

    print(PRIMER)
    print(f"{len(annotation.labels)} done, {len(remaining)} to go. Ctrl-C or q saves and stops.")
    print()

    store = FrozenFixtureStore()
    try:
        for position, case_id in enumerate(remaining, start=len(annotation.labels) + 1):
            print("=" * 78)
            print(f"[{position}/{len(case_ids)}]  case {case_id}")
            print("=" * 78)
            print(render(store.load_case(case_id)))
            print()
            disposition = _choose("Disposition", DISPOSITIONS)
            reason = _choose("Reason code", REASON_CODES)
            note = input("Note (optional, one line): ").strip()
            annotation.labels[case_id] = AnnotatedCase(
                disposition=disposition,
                reason_code=reason,
                note=note,
                annotated_at=datetime.now(UTC).isoformat(),
            )
            annotation.save(path)
            print(f"  saved -> {path.relative_to(REPO_ROOT)}")
            print()
    except KeyboardInterrupt:
        print()
        print(f"stopped; {len(annotation.labels)}/{len(case_ids)} saved in {path}")
        return 0

    print(f"all {len(case_ids)} cases annotated. Compare with:")
    print(f"  python tools/agreement.py {path.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
