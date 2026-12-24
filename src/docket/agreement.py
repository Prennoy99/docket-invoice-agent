"""Annotation agreement against the frozen golden labels.

The README's known limits say: "The labels were authored and reviewed by one
person. There is no second annotator and no inter-annotator agreement
number." This module is the number. `tools/annotate.py` collects a blind
re-labelling of the golden 30 -- it shows the annotator the rendered
documents and nothing else -- and `tools/agreement.py` compares that file
with `evals/golden/day3_labels.json` here.

Two honesty rules are built in rather than left to the README:

- The annotation file records the annotator's *relationship* to the
  original labels. A second person gives inter-annotator agreement. The
  original author re-labelling later gives intra-annotator (test-retest)
  reliability, which is a weaker and different statement, and the report
  says which one it is in its first line.
- Nothing here writes to `evals/golden/`. A disagreement is reported, not
  resolved; resolving one would be a new freeze act, by a human.

Cohen's kappa is used because it is the standard two-rater chance-corrected
statistic and needs no library. It is computed separately for the
disposition (the five-value action) and for the reason code (the finer
pattern), since agreeing on what to do is the load-bearing claim and
agreeing on why is the stricter one.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

REPO_ROOT = Path(__file__).resolve().parents[2]
GOLDEN_LABELS_PATH = REPO_ROOT / "evals" / "golden" / "day3_labels.json"
ANNOTATIONS_DIR = REPO_ROOT / "evals" / "annotations"

Relationship = Literal["independent", "original_author"]
RELATIONSHIP_LABELS: dict[str, str] = {
    "independent": "inter-annotator agreement (a second person, blind to the frozen labels)",
    "original_author": (
        "intra-annotator test-retest reliability (the original author re-labelling "
        "blind; NOT a second annotator)"
    ),
}


@dataclass(frozen=True)
class AnnotatedCase:
    disposition: str
    reason_code: str
    note: str
    annotated_at: str


@dataclass
class AnnotationFile:
    annotator: str
    relationship: Relationship
    started_at: str
    labels: dict[str, AnnotatedCase]

    @classmethod
    def new(cls, annotator: str, relationship: Relationship) -> AnnotationFile:
        return cls(
            annotator=annotator,
            relationship=relationship,
            started_at=datetime.now(UTC).isoformat(),
            labels={},
        )

    @classmethod
    def load(cls, path: Path) -> AnnotationFile:
        document = json.loads(path.read_text(encoding="utf-8"))
        relationship = str(document["relationship"])
        if relationship not in RELATIONSHIP_LABELS:
            raise ValueError(f"{path}: unknown relationship {relationship!r}")
        return cls(
            annotator=str(document["annotator"]),
            relationship=relationship,  # type: ignore[arg-type]  # validated just above
            started_at=str(document["started_at"]),
            labels={
                case_id: AnnotatedCase(
                    disposition=str(entry["disposition"]),
                    reason_code=str(entry["reason_code"]),
                    note=str(entry.get("note", "")),
                    annotated_at=str(entry["annotated_at"]),
                )
                for case_id, entry in document["labels"].items()
            },
        )

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {
                    "annotator": self.annotator,
                    "relationship": self.relationship,
                    "started_at": self.started_at,
                    "blind": (
                        "collected by tools/annotate.py, which shows the rendered documents "
                        "only -- never the frozen label or any implementation output"
                    ),
                    "labels": {
                        case_id: {
                            "disposition": entry.disposition,
                            "reason_code": entry.reason_code,
                            "note": entry.note,
                            "annotated_at": entry.annotated_at,
                        }
                        for case_id, entry in sorted(self.labels.items())
                    },
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )


def cohen_kappa(first: list[str], second: list[str]) -> float:
    """Cohen's kappa for two raters over the same items.

    Returns 1.0 when both raters agree on every item and used a single
    category throughout (chance agreement is then also 1, and the usual
    formula is 0/0; perfect agreement is the honest reading). Returns NaN
    only when chance agreement is 1 but observed agreement is not, which
    cannot happen with a single shared category and is left undefined.
    """
    if len(first) != len(second):
        raise ValueError("rater lists must be the same length")
    if not first:
        raise ValueError("no items to compare")
    n = len(first)
    observed = sum(1 for a, b in zip(first, second, strict=True) if a == b) / n
    counts_first = Counter(first)
    counts_second = Counter(second)
    expected = sum(
        (counts_first[category] / n) * (counts_second[category] / n)
        for category in set(first) | set(second)
    )
    if math.isclose(expected, 1.0):
        return 1.0 if math.isclose(observed, 1.0) else math.nan
    return (observed - expected) / (1.0 - expected)


def interpret_kappa(kappa: float) -> str:
    """The Landis & Koch (1977) bands, the conventional reading of kappa.
    Reported alongside the number, never instead of it.
    """
    if math.isnan(kappa):
        return "undefined"
    if kappa < 0:
        return "poor (worse than chance)"
    if kappa < 0.21:
        return "slight"
    if kappa < 0.41:
        return "fair"
    if kappa < 0.61:
        return "moderate"
    if kappa < 0.81:
        return "substantial"
    return "almost perfect"


@dataclass(frozen=True)
class Disagreement:
    case_id: str
    golden_disposition: str
    annotated_disposition: str
    golden_reason: str
    annotated_reason: str
    annotator_note: str


@dataclass(frozen=True)
class AgreementReport:
    annotator: str
    relationship: Relationship
    cases_compared: int
    cases_in_golden_set: int
    disposition_agreement: float
    disposition_kappa: float
    reason_agreement: float
    reason_kappa: float
    disagreements: tuple[Disagreement, ...]


def load_golden_labels(path: Path = GOLDEN_LABELS_PATH) -> dict[str, dict[str, Any]]:
    document = json.loads(path.read_text(encoding="utf-8"))
    return {label["case_id"]: label for label in document["labels"]}


def compare(annotation: AnnotationFile, golden: dict[str, dict[str, Any]]) -> AgreementReport:
    """Compare an annotation file with the golden labels over the cases the
    annotator actually completed. A partial file gives a partial number and
    the report says over how many cases.
    """
    case_ids = [case_id for case_id in golden if case_id in annotation.labels]
    if not case_ids:
        raise ValueError("the annotation file covers none of the golden cases")

    golden_dispositions = [str(golden[c]["expected_disposition"]) for c in case_ids]
    annotated_dispositions = [annotation.labels[c].disposition for c in case_ids]
    golden_reasons = [str(golden[c]["reason_code"]) for c in case_ids]
    annotated_reasons = [annotation.labels[c].reason_code for c in case_ids]

    disagreements = tuple(
        Disagreement(
            case_id=c,
            golden_disposition=gd,
            annotated_disposition=ad,
            golden_reason=gr,
            annotated_reason=ar,
            annotator_note=annotation.labels[c].note,
        )
        for c, gd, ad, gr, ar in zip(
            case_ids,
            golden_dispositions,
            annotated_dispositions,
            golden_reasons,
            annotated_reasons,
            strict=True,
        )
        if gd != ad or gr != ar
    )

    n = len(case_ids)
    return AgreementReport(
        annotator=annotation.annotator,
        relationship=annotation.relationship,
        cases_compared=n,
        cases_in_golden_set=len(golden),
        disposition_agreement=sum(
            1 for a, b in zip(golden_dispositions, annotated_dispositions, strict=True) if a == b
        )
        / n,
        disposition_kappa=cohen_kappa(golden_dispositions, annotated_dispositions),
        reason_agreement=sum(
            1 for a, b in zip(golden_reasons, annotated_reasons, strict=True) if a == b
        )
        / n,
        reason_kappa=cohen_kappa(golden_reasons, annotated_reasons),
        disagreements=disagreements,
    )


def _fmt_kappa(kappa: float) -> str:
    return "undefined" if math.isnan(kappa) else f"{kappa:.2f}"


def format_report(report: AgreementReport, *, markdown: bool = False) -> str:
    kind = RELATIONSHIP_LABELS[report.relationship]
    coverage = f"{report.cases_compared}/{report.cases_in_golden_set} golden cases"
    if markdown:
        lines = [
            f"**{kind}** -- annotator `{report.annotator}`, {coverage}.",
            "",
            "| Level | Raw agreement | Cohen's kappa | Reading |",
            "|---|---|---|---|",
            f"| Disposition (5 values) | {report.disposition_agreement:.1%} | "
            f"{_fmt_kappa(report.disposition_kappa)} | "
            f"{interpret_kappa(report.disposition_kappa)} |",
            f"| Reason code (6 values) | {report.reason_agreement:.1%} | "
            f"{_fmt_kappa(report.reason_kappa)} | {interpret_kappa(report.reason_kappa)} |",
        ]
        if report.disagreements:
            lines += ["", f"{len(report.disagreements)} disagreement(s):", ""]
            lines += ["| Case | Golden | Annotator | Annotator's note |", "|---|---|---|---|"]
            for d in report.disagreements:
                lines.append(
                    f"| `{d.case_id}` | {d.golden_disposition} / {d.golden_reason} | "
                    f"{d.annotated_disposition} / {d.annotated_reason} | "
                    f"{d.annotator_note or ''} |"
                )
        return "\n".join(lines)

    lines = [
        f"Kind:      {kind}",
        f"Annotator: {report.annotator}",
        f"Coverage:  {coverage}",
        "",
        f"Disposition agreement: {report.disposition_agreement:.1%}   "
        f"kappa {_fmt_kappa(report.disposition_kappa)} "
        f"({interpret_kappa(report.disposition_kappa)})",
        f"Reason-code agreement: {report.reason_agreement:.1%}   "
        f"kappa {_fmt_kappa(report.reason_kappa)} ({interpret_kappa(report.reason_kappa)})",
    ]
    if report.disagreements:
        lines += ["", f"{len(report.disagreements)} disagreement(s):"]
        for d in report.disagreements:
            lines.append(
                f"- {d.case_id}: golden {d.golden_disposition}/{d.golden_reason}, "
                f"annotator {d.annotated_disposition}/{d.annotated_reason}"
            )
            if d.annotator_note:
                lines.append(f"    note: {d.annotator_note}")
    else:
        lines += ["", "No disagreements."]
    return "\n".join(lines)
