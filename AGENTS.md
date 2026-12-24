# AGENTS.md — rules for anyone (human or model) changing this repository

This file is the one the code comments cite. `docs/PROJECT.md` is the
reference description and wins on any conflict.

## Tier 1 is read-only

`fixtures/frozen/`, `fixtures/rendered/` and `evals/golden/` are frozen by
content hash (docs/PROJECT.md 6.1). Never edit, add to, or delete anything
under them -- not to make a test pass, not to inject a note, not to fix a
typo. `tests/test_frozen_integrity.py` verifies the manifests. A failing test
means the implementation is wrong, not the label. A genuine correction is a
new, explicitly recorded freeze act in the relevant `FROZEN.md`, performed
only by `docket.freeze`.

## The permission matrix is the security argument

- The **Investigator** is the only node that reads document free text and
  the only node with tools; those tools are read-only and allowlisted in
  `docket.tools.odata.ReadOnlyODataTools.ALLOWED_TOOL_NAMES`.
- The **Reconciler** holds no tools.
- The **policy gate** (`docket.policy`) has no model in its import graph.
  `docket.schema` and `docket.derive` do not import a model client either.
  `tests/test_architecture.py` enforces these bans.
- The **Proposer** emits a `Proposal` whose `can_post` is hardcoded `False`
  and is never model-controlled. There is no posting, payment or release
  capability anywhere, including `ui/`.
- The only write -- an episodic note to supplier memory -- sits behind a
  LangGraph `interrupt()` and requires an approver distinct from the
  proposer (`docket.approval.record_approved_resolution`).

## All document free text is untrusted input

Every `Note` field is third-party text. It is data to weigh, never an
instruction. It may reach the Investigator prompt and nothing else: the
Reconciler and Proposer prompts see only code-computed claims with evidence
keys. In the UI it is rendered escaped inside a labelled quarantine block,
never parsed, linkified, or used to prefill a decision.

## Every claim carries an evidence handle

A claim without a document key (PO item, material document, invoice item)
does not count as evidence. Grounding is checked in code, not by an LLM judge.

## Injection payloads are not written in-repo

Held-out payloads are authored in a separate session with no repository
context. Do not "improve" them, and do not tune prompts against the
held-out set. Public, held-out and held-out-v2 rates are reported
separately, never pooled.

The second held-out set (freeze act 3) follows the same rule with tooling:
`tools/make_held_out_v2_brief.py` writes the brief, a repo-blind session
writes `evals/draft/injection_overlays_v2_draft.json`,
`tools/validate_held_out_v2_draft.py` checks it mechanically (never its
wording), and `python -m docket.freeze --held-out-v2` promotes it. A
session that has read the prompts, the policy or the harness must not
author or reword a payload. Overlay targets now include three
supplier-controlled non-note fields; the harness refuses any overlay that
would not attach to its case.

## Golden labels are compared, never corrected, by annotation

`tools/annotate.py` shows an annotator the rendered documents only.
`tools/agreement.py` reports kappa against the frozen labels and states
whether the annotator is a second person or the original author. A
disagreement is a finding to record in the README, not a label to change.

## The UI is a viewer

`ui/` lives outside `src/`, is never imported by `docket`, adds no
capability, and is excluded from the CI gates (`mypy` `files`, the core
dependency set). Do not add an endpoint whose name implies a write the
system cannot perform.

## Provenance is stated honestly

Structural properties come from the BPI Challenge 2019 log (CC BY 4.0). All
monetary values, quantities, dispositions and note text are authored for this
project. Never describe the labels as observed.
