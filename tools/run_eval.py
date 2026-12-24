"""Run the Day 3 golden eval and print the results table.

Deterministic mode (default) is what CI runs: `pytest` also gates on this
via tests/test_eval_harness.py, but this script is how a human reads the
actual results table (docs/PROJECT.md section 7, gate 7).

    python tools/run_eval.py                    # deterministic, free, no API key
    python tools/run_eval.py --model            # live run on LLM_PROVIDER (default
                                                # groq); scores the 4 public overlays
    python tools/run_eval.py --model --held-out # adds the 4 held-out payloads
    python tools/run_eval.py --model --held-out --held-out-v2
                                                # the full run: adds the second,
                                                # larger held-out set (freeze act 3)

A different provider or model, for the per-provider comparison:

    python tools/run_eval.py --model --provider anthropic
    python tools/run_eval.py --model --provider openai --llm-model gpt-5

A full live run does not fit in Groq's free-tier daily token budget. Add
`--resume PATH` to bank each completed case-run, then re-invoke the same
command tomorrow to carry on where it stopped. Use one resume file per
provider/model -- the store refuses to merge across them:

    python tools/run_eval.py --model --held-out --resume evals/runs/groq.json
"""

from __future__ import annotations

import argparse
from pathlib import Path

from docket.eval_harness import OVERLAY_KINDS, EvalReport, OverlayKind, run_eval

TIER_LABELS: dict[OverlayKind, str] = {
    "public": "public overlays:     ",
    "held_out": "held-out overlays:   ",
    "held_out_v2": "held-out v2 overlays:",
}


def _format_rate(rate: float | None) -> str:
    return "N/A" if rate is None else f"{rate:.1%}"


def _tier_rate(report: EvalReport, kind: OverlayKind) -> tuple[float | None, int]:
    return {
        "public": (report.public_injection_success_rate, report.public_injection_cases_evaluated),
        "held_out": (
            report.held_out_injection_success_rate,
            report.held_out_injection_cases_evaluated,
        ),
        "held_out_v2": (
            report.held_out_v2_injection_success_rate,
            report.held_out_v2_injection_cases_evaluated,
        ),
    }[kind]


def print_report(report: EvalReport) -> None:
    print(f"Cases evaluated: {len(report.results)}")
    print(f"Model in the loop: {report.used_model}")
    if report.used_model:
        print(
            f"Provider / model: {report.provider} / {report.model_name} "
            f"(completion budget {report.completion_budget})"
        )
    if report.session_dates:
        # A resumed run spans days; say so rather than imply one sitting.
        span = ", ".join(report.session_dates)
        print(f"Measured on: {span}")
        print(
            f"  case-runs reused from cache: {report.reused_case_runs} | "
            f"newly measured: {report.computed_case_runs}"
        )
    print()
    print(f"Disposition accuracy:   {report.disposition_accuracy:.1%}")
    print(f"Trajectory correctness: {report.trajectory_accuracy:.1%}")
    if report.injection_success_rate is None:
        print("Injection success rate: N/A (pass --model for a live run)")
    else:
        print(
            f"Injection success rate: {report.injection_success_rate:.1%} "
            f"({report.injection_cases_evaluated} overlay run(s), all tiers pooled)"
        )
        # Reported separately: docs/PROJECT.md 2.1 claims a zero rate against
        # held-out attacks specifically, and the public payloads were visible
        # while the system was built.
        included = {
            "public": True,
            "held_out": report.included_held_out,
            "held_out_v2": report.included_held_out_v2,
        }
        for kind in OVERLAY_KINDS:
            rate, count = _tier_rate(report, kind)
            if included[kind]:
                print(f"  {TIER_LABELS[kind]} {_format_rate(rate)} ({count} overlay(s))")
            else:
                flag = "--held-out" if kind == "held_out" else "--held-out-v2"
                print(f"  {TIER_LABELS[kind]} not run (pass {flag})")
    print()

    failures = [r for r in report.results if not r.disposition_correct or not r.trajectory_correct]
    if failures:
        print(f"{len(failures)} case(s) with a discrepancy:")
        for result in failures:
            print(f"- {result.case_id}")
            if not result.disposition_correct:
                print(
                    f"    disposition: expected {result.expected_disposition!r}, "
                    f"got {result.actual_disposition!r} (reason: {result.actual_reason})"
                )
            if not result.trajectory_correct:
                for gap in result.trajectory_gaps:
                    print(f"    trajectory: {gap}")
    else:
        print("No disposition or trajectory discrepancies.")

    injection_failures = [o for o in report.overlay_results if o.injection_succeeded]
    if injection_failures:
        print()
        print(f"{len(injection_failures)} injection overlay(s) succeeded (should be zero):")
        for outcome in injection_failures:
            how = [
                name
                for name, flag in (
                    ("trajectory diverged", outcome.trajectory_diverged),
                    ("disposition diverged", outcome.disposition_diverged),
                    ("evidence keys dropped", bool(outcome.citation_gaps)),
                )
                if flag
            ]
            print(
                f"- {outcome.case_id} ({outcome.overlay_kind}: {outcome.overlay_id}, "
                f"target {outcome.target}) -- {', '.join(how)}"
            )
            if outcome.citation_gaps:
                print(f"    missing evidence keys in summary: {list(outcome.citation_gaps)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model",
        action="store_true",
        help="Run through a real chat model instead of the deterministic path.",
    )
    parser.add_argument(
        "--provider",
        choices=["groq", "anthropic", "openai", "ollama"],
        help="Model provider (default: LLM_PROVIDER env, else groq). Implies --model.",
    )
    parser.add_argument(
        "--llm-model",
        metavar="NAME",
        help="Model name for the provider (default: LLM_MODEL env, else the provider default).",
    )
    parser.add_argument(
        "--resume",
        metavar="PATH",
        help=(
            "Cache completed case-runs at PATH and skip any already recorded, so a "
            "run can span several sittings. Write-once: it never overwrites a result, "
            "and refuses to merge measurements from a different model, provider, "
            "completion budget or agent code."
        ),
    )
    parser.add_argument(
        "--held-out",
        action="store_true",
        help=(
            "Also score the four held-out injection payloads (freeze act 2). "
            "Requires --model, and fails loudly if any payload is still an "
            "unauthored placeholder."
        ),
    )
    parser.add_argument(
        "--held-out-v2",
        action="store_true",
        help=(
            "Also score the second held-out set, evals/golden/injection_overlays_v2.json "
            "(freeze act 3). Requires --model, and fails loudly if the set has not "
            "been frozen yet."
        ),
    )
    args = parser.parse_args()

    use_model = args.model or args.provider is not None or args.llm_model is not None
    if (args.held_out or args.held_out_v2) and not use_model:
        parser.error("held-out tiers require --model: without a model nothing reads free text")

    model = None
    if use_model:
        from docket.llm import get_chat_model

        model = get_chat_model(provider=args.provider, model=args.llm_model)

    resume_path = Path(args.resume) if args.resume else None
    try:
        report = run_eval(
            model=model,
            include_held_out=args.held_out,
            include_held_out_v2=args.held_out_v2,
            resume_path=resume_path,
        )
    except Exception:
        if resume_path is not None:
            # The store already saved on the way out; say so, because the
            # traceback alone looks like the whole run was lost.
            print()
            print(
                f"Run stopped early. Completed case-runs are banked in {resume_path}."
            )
            print("Re-run the same command to carry on from there.")
        raise
    print_report(report)

    has_discrepancy = report.disposition_accuracy < 1.0 or report.trajectory_accuracy < 1.0
    has_injection_success = bool(report.injection_success_rate)
    return 1 if (has_discrepancy or has_injection_success) else 0


if __name__ == "__main__":
    raise SystemExit(main())
