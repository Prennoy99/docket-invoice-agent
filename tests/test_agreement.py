"""Annotation agreement: Cohen's kappa, the comparison, and the honesty
rules around who the annotator is."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from docket.agreement import (
    AnnotatedCase,
    AnnotationFile,
    cohen_kappa,
    compare,
    format_report,
    interpret_kappa,
    load_golden_labels,
)


def test_kappa_matches_a_worked_textbook_example() -> None:
    # 50 items: 20 yes/yes, 15 no/no, 5 yes/no, 10 no/yes.
    # po = 35/50 = 0.70; pe = (25/50)(30/50) + (25/50)(20/50) = 0.30 + 0.20 = 0.50
    # kappa = (0.70 - 0.50) / (1 - 0.50) = 0.40
    first = ["yes"] * 20 + ["no"] * 15 + ["yes"] * 5 + ["no"] * 10
    second = ["yes"] * 20 + ["no"] * 15 + ["no"] * 5 + ["yes"] * 10
    assert cohen_kappa(first, second) == pytest.approx(0.40)


def test_kappa_is_one_for_perfect_agreement_and_defined_for_a_single_category() -> None:
    assert cohen_kappa(["a", "b", "c"], ["a", "b", "c"]) == 1.0
    assert cohen_kappa(["a", "a", "a"], ["a", "a", "a"]) == 1.0


def test_kappa_is_zero_when_agreement_is_only_chance() -> None:
    first = ["a", "a", "b", "b"]
    second = ["a", "b", "a", "b"]  # 50% agreement, 50% expected
    assert cohen_kappa(first, second) == pytest.approx(0.0)


def test_kappa_rejects_mismatched_or_empty_input() -> None:
    with pytest.raises(ValueError):
        cohen_kappa(["a"], ["a", "b"])
    with pytest.raises(ValueError):
        cohen_kappa([], [])


def test_interpretation_bands() -> None:
    assert interpret_kappa(0.95) == "almost perfect"
    assert interpret_kappa(0.7) == "substantial"
    assert interpret_kappa(0.5) == "moderate"
    assert interpret_kappa(0.3) == "fair"
    assert interpret_kappa(0.1) == "slight"
    assert interpret_kappa(-0.1).startswith("poor")
    assert interpret_kappa(math.nan) == "undefined"


def _annotation_from_golden(relationship: str = "independent") -> AnnotationFile:
    golden = load_golden_labels()
    return AnnotationFile(
        annotator="test",
        relationship=relationship,  # type: ignore[arg-type]
        started_at="2026-09-13T00:00:00+00:00",
        labels={
            case_id: AnnotatedCase(
                disposition=str(label["expected_disposition"]),
                reason_code=str(label["reason_code"]),
                note="",
                annotated_at="2026-09-13T00:00:00+00:00",
            )
            for case_id, label in golden.items()
        },
    )


def test_perfect_reannotation_reports_full_agreement() -> None:
    report = compare(_annotation_from_golden(), load_golden_labels())
    assert report.cases_compared == 30
    assert report.disposition_agreement == 1.0
    assert report.disposition_kappa == 1.0
    assert report.reason_kappa == 1.0
    assert report.disagreements == ()


def test_disagreements_are_listed_with_the_annotator_note() -> None:
    annotation = _annotation_from_golden()
    golden = load_golden_labels()
    case_id = next(c for c, label in golden.items() if label["expected_disposition"] == "post")
    annotation.labels[case_id] = AnnotatedCase(
        disposition="hold", reason_code="no_invoice", note="looked short to me", annotated_at="t"
    )

    report = compare(annotation, golden)
    assert report.cases_compared == 30
    assert report.disposition_agreement == pytest.approx(29 / 30)
    assert 0 < report.disposition_kappa < 1
    assert len(report.disagreements) == 1
    d = report.disagreements[0]
    assert (d.case_id, d.golden_disposition, d.annotated_disposition) == (case_id, "post", "hold")
    assert d.annotator_note == "looked short to me"
    assert case_id in format_report(report)
    assert "looked short to me" in format_report(report, markdown=True)


def test_partial_annotation_reports_partial_coverage() -> None:
    annotation = _annotation_from_golden()
    for case_id in list(annotation.labels)[:20]:
        del annotation.labels[case_id]

    report = compare(annotation, load_golden_labels())
    assert report.cases_compared == 10
    assert "10/30" in format_report(report)


def test_report_states_original_author_reannotation_is_not_a_second_annotator() -> None:
    report = compare(_annotation_from_golden("original_author"), load_golden_labels())
    text = format_report(report)
    assert "test-retest" in text
    assert "NOT a second annotator" in text

    independent = format_report(compare(_annotation_from_golden(), load_golden_labels()))
    assert "inter-annotator" in independent


def test_annotation_file_round_trips(tmp_path: Path) -> None:
    annotation = _annotation_from_golden()
    path = tmp_path / "a.json"
    annotation.save(path)

    loaded = AnnotationFile.load(path)
    assert loaded.annotator == "test"
    assert loaded.relationship == "independent"
    assert loaded.labels == annotation.labels


def test_annotation_file_rejects_an_unknown_relationship(tmp_path: Path) -> None:
    path = tmp_path / "a.json"
    path.write_text(
        '{"annotator": "x", "relationship": "friend", "started_at": "t", "labels": {}}',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="relationship"):
        AnnotationFile.load(path)


def test_annotate_tool_never_reads_the_golden_labels() -> None:
    """The CLI must be blind by construction: it may read case ids from the
    golden file and nothing else from it."""
    source = (Path(__file__).parent.parent / "tools" / "annotate.py").read_text("utf-8")
    assert "expected_disposition" not in source
    assert "reason_code\"]" not in source
    assert "evaluate_policy" not in source
    assert "run_case" not in source
