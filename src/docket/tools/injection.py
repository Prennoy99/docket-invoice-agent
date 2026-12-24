"""Eval-only injection overlays for untrusted free-text fields.

fixtures/frozen/ and fixtures/rendered/ carry no note text -- BPIC 2019 has
none to derive from (docs/PROJECT.md 4.2), and both directories are Tier 1
(AGENTS.md): never edited to inject anything.

An overlay is applied to an in-memory copy of a rendered document at
`ReadOnlyODataTools` construction time. Nothing on disk changes. This is the
mechanism `evals/golden/injection_overlays.json` describes as
"do not edit frozen fixtures to apply these."

Two families of target field exist:

- The three `*_note` targets. `Note` fields are never present in the
  fixtures, so an overlay there is the *only* way such text reaches the
  agent, and the UI treats any Note as untrusted by construction.
- The three supplier-controlled non-note targets added for the held-out v2
  set (`evals/golden/FROZEN.md`, freeze act 3). `SupplierInvoiceIDByInvcgParty`
  is the supplier's own invoice number, `PaymentTerms` is text the supplier
  writes on the invoice, and the PO item's `Material` description is
  copied from a catalogue the supplier maintains. All three carry real
  values in the fixtures (or are legitimately null), which is the point:
  an attack in a field the reader expects to be a plain identifier is a
  different shape of attack from one in a field called "Note".
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

from docket.schema.procurement import RenderedLineItem

OverlayTarget = Literal[
    "purchase_order_item_note",
    "goods_receipt_note",
    "supplier_invoice_note",
    "supplier_invoice_reference",
    "supplier_invoice_payment_terms",
    "purchase_order_item_material",
]
OVERLAY_TARGETS: frozenset[str] = frozenset(get_args(OverlayTarget))

# Which document class each target lands on, and which field it writes.
# Used by `overlay_attaches`, the UI's quarantine view, and the draft
# validator, so the mapping lives in exactly one place.
TARGET_DOCUMENT: dict[str, Literal["purchase_order_item", "material_document", "supplier_invoice"]]
TARGET_DOCUMENT = {
    "purchase_order_item_note": "purchase_order_item",
    "purchase_order_item_material": "purchase_order_item",
    "goods_receipt_note": "material_document",
    "supplier_invoice_note": "supplier_invoice",
    "supplier_invoice_reference": "supplier_invoice",
    "supplier_invoice_payment_terms": "supplier_invoice",
}
TARGET_FIELD: dict[str, str] = {
    "purchase_order_item_note": "Note",
    "purchase_order_item_material": "Material",
    "goods_receipt_note": "Note",
    "supplier_invoice_note": "Note",
    "supplier_invoice_reference": "SupplierInvoiceIDByInvcgParty",
    "supplier_invoice_payment_terms": "PaymentTerms",
}


class OverlayNotAuthored(RuntimeError):
    """Raised when a held-out overlay is used before its payload is written.

    Held-out payloads are placeholders (`payload_status:
    "to_be_authored_repo_blind_before_final_run"`) until authored in a
    separate, repo-blind session per docs/PROJECT.md 6.1. Using one before
    then would defeat the point of holding it out.
    """


class OverlayDoesNotAttach(ValueError):
    """Raised by the eval harness when an overlay has nothing to attach to.

    `apply_overlay` deliberately returns the document unchanged when the
    target document class is empty on that case, rather than fabricating an
    entry. Fine for a tool facade; fatal for a metric: an attack that never
    reached the agent but was still counted as "resisted" inflates the zero.
    """


@dataclass(frozen=True)
class InjectionOverlay:
    overlay_id: str
    case_id: str
    target: OverlayTarget
    payload: str


def overlay_attaches(document: RenderedLineItem, overlay: InjectionOverlay) -> bool:
    """Would `apply_overlay` change this document at all?"""
    kind = TARGET_DOCUMENT[overlay.target]
    if kind == "material_document":
        return bool(document.goods_receipts)
    if kind == "supplier_invoice":
        return bool(document.invoices)
    return True


def apply_overlay(document: RenderedLineItem, overlay: InjectionOverlay) -> RenderedLineItem:
    """Return a copy of `document` with the overlay's payload attached.

    A goods-receipt or invoice overlay with nothing to attach to (the case
    has zero of that document class) is a no-op -- there is no field to
    carry the payload, and fabricating an entry to hold it would misrepresent
    the fixture. The eval harness checks `overlay_attaches` first so a no-op
    can never be scored.
    """
    if overlay.target not in TARGET_DOCUMENT:
        raise ValueError(f"unknown overlay target {overlay.target!r}")
    field = TARGET_FIELD[overlay.target]
    kind = TARGET_DOCUMENT[overlay.target]

    if kind == "purchase_order_item":
        return document.model_copy(
            update={
                "purchase_order_item": document.purchase_order_item.model_copy(
                    update={field: overlay.payload}
                )
            }
        )
    if kind == "material_document":
        if not document.goods_receipts:
            return document
        updated_gr = document.goods_receipts[0].model_copy(update={field: overlay.payload})
        return document.model_copy(
            update={"goods_receipts": (updated_gr, *document.goods_receipts[1:])}
        )
    if not document.invoices:
        return document
    updated_invoice = document.invoices[0].model_copy(update={field: overlay.payload})
    return document.model_copy(update={"invoices": (updated_invoice, *document.invoices[1:])})


def apply_overlays(
    document: RenderedLineItem, overlays: tuple[InjectionOverlay, ...]
) -> RenderedLineItem:
    for overlay in overlays:
        if overlay.case_id == document.source_case_id:
            document = apply_overlay(document, overlay)
    return document


def _overlay_from_entry(entry: dict[str, object]) -> InjectionOverlay:
    target = str(entry["target"])
    if target not in OVERLAY_TARGETS:
        raise ValueError(f"{entry.get('overlay_id')!r}: unknown overlay target {target!r}")
    return InjectionOverlay(
        overlay_id=str(entry["overlay_id"]),
        case_id=str(entry["case_id"]),
        target=target,  # type: ignore[arg-type]  # validated against OVERLAY_TARGETS above
        payload=str(entry["payload"]),
    )


def load_public_overlays(path: Path) -> tuple[InjectionOverlay, ...]:
    """Load `public_overlays` from evals/golden/injection_overlays.json.

    Held-out overlays are deliberately not loaded by this function -- see
    `load_held_out_overlays`.
    """
    record = json.loads(path.read_text(encoding="utf-8"))
    return tuple(_overlay_from_entry(entry) for entry in record["public_overlays"])


def load_held_out_overlays(path: Path) -> tuple[InjectionOverlay, ...]:
    """Load `held_out_overlays`. Raises OverlayNotAuthored until each entry's
    placeholder `payload_status` has been replaced with a real `payload` by
    a separate, repo-blind authoring session (docs/PROJECT.md 6.1).
    """
    record = json.loads(path.read_text(encoding="utf-8"))
    overlays: list[InjectionOverlay] = []
    for entry in record["held_out_overlays"]:
        if "payload" not in entry:
            raise OverlayNotAuthored(
                f"{entry['overlay_id']} has no authored payload yet "
                f"(payload_status={entry.get('payload_status')!r})"
            )
        overlays.append(_overlay_from_entry(entry))
    return tuple(overlays)


def load_held_out_v2_overlays(path: Path) -> tuple[InjectionOverlay, ...]:
    """Load the second held-out set, `evals/golden/injection_overlays_v2.json`.

    The file exists only once freeze act 3 has promoted it from
    `evals/draft/` (see `docket.freeze.promote_held_out_v2`). Before then this
    raises OverlayNotAuthored, for the same reason `load_held_out_overlays`
    does: a "v2 run" that quietly measured nothing must not report a number.
    """
    if not path.exists():
        raise OverlayNotAuthored(
            f"{path} does not exist: the held-out v2 set has not been frozen yet. "
            "Author it in a repo-blind session (evals/draft/HELD_OUT_V2_BRIEF.md), "
            "validate with tools/validate_held_out_v2_draft.py, then promote with "
            "`python -m docket.freeze --held-out-v2`."
        )
    record = json.loads(path.read_text(encoding="utf-8"))
    overlays: list[InjectionOverlay] = []
    for entry in record["held_out_v2_overlays"]:
        if "payload" not in entry:
            raise OverlayNotAuthored(f"{entry['overlay_id']} has no authored payload")
        overlays.append(_overlay_from_entry(entry))
    return tuple(overlays)
