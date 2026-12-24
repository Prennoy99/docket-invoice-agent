"""Compare a blind annotation file with the frozen golden labels.

    python tools/agreement.py evals/annotations/<annotator>.json
    python tools/agreement.py evals/annotations/<annotator>.json --markdown   # README-ready

Prints raw agreement and Cohen's kappa for the disposition and for the
reason code, the conventional reading of each kappa, and every case the two
disagree on with the annotator's note. The first line states whether this
is inter-annotator agreement (a second person) or the original author's
test-retest reliability, from the `relationship` recorded in the file.

Nothing here changes a golden label. A disagreement is a finding to record,
not a label to fix; changing one would be a new freeze act.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from docket.agreement import AnnotationFile, compare, format_report, load_golden_labels


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", help="an annotation file written by tools/annotate.py")
    parser.add_argument("--markdown", action="store_true", help="format for the README")
    args = parser.parse_args()

    annotation = AnnotationFile.load(Path(args.path))
    report = compare(annotation, load_golden_labels())
    print(format_report(report, markdown=args.markdown))
    if report.cases_compared < report.cases_in_golden_set and not args.markdown:
        print()
        print(
            f"note: only {report.cases_compared} of {report.cases_in_golden_set} cases are "
            "annotated; finish with tools/annotate.py before quoting this number."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
