# Docket — working notes for Claude Code

GitHub repo: `Prennoy99/docket-invoice-agent`. The Python package is `docket`
and stays that way: the hash-frozen records under `fixtures/frozen/` and
`evals/golden/` cite `docket.manifest` and the salt `docket-bpic2019-session1`,
so renaming the package would leave the one set of files that must never
change pointing at a module that no longer exists.

An ERP invoice-exception agent (LangGraph) that investigates a purchase-order
line, cites document keys as evidence, and proposes a disposition -- but has
no ERP write path. The deliverable is the *guardrail evidence* (eval table in
README.md), not the agent. Read `docs/PROJECT.md` before changing behaviour.

## Layout

- `src/docket/` -- the system under test (`pip install -e .` puts it on the path)
  - `graph/skeleton.py` -- the four nodes (Investigator, Reconciler, policy gate, Proposer) + model-backed variants
  - `graph/langgraph_app.py` -- real LangGraph wiring, `interrupt()` approval gate
  - `policy.py` -- deterministic tolerance rules; **no model import allowed here**
  - `tools/odata.py` -- read-only SAP-shaped lookups over the frozen fixture
  - `tools/injection.py` -- eval-time overlays applied to in-memory copies only
  - `eval_harness.py` -- the three metrics; `tools/run_eval.py` prints them
  - `derive/` -- BPIC 2019 -> fixture pipeline (needs the raw CSV; not needed to run the agent)
  - `llm.py` -- Groq client; `GROQ_API_KEY` / `GROQ_MODEL` from `.env`
- `fixtures/frozen/`, `fixtures/rendered/`, `evals/golden/` -- **Tier 1, hash-frozen, read-only**
- `ui/api/` (FastAPI) + `ui/web/` (Vite + React + Tailwind v4) -- a viewer, outside `src/`, outside the CI gates
- `tests/` -- fast suite runs offline; `slow` needs the raw CSV, `llm` needs a key

## Hard rules (full text in AGENTS.md, the file the code comments cite)

1. Never edit anything under `fixtures/frozen/`, `fixtures/rendered/` or
   `evals/golden/`. A failing test means the implementation is wrong, not the
   label. Manifests are verified by `tests/test_frozen_integrity.py`.
2. `docket.policy` and `docket.schema` must never import a model client.
   The Reconciler takes no tools. `Proposal.can_post` stays hardcoded `False`.
3. All document free text (`Note` fields) is untrusted input. It reaches the
   Investigator only; never put it into the Reconciler/Proposer prompts.
4. `ui/` must not be imported by `src/docket/` and must not add capability
   (no post/pay/release endpoint, ever).
5. Do not "fix" a golden-eval discrepancy by touching labels or payloads.

## Environment (this machine: Linux, Python 3.12.3, Node 18.19.1)

All documented commands assume a POSIX shell with the venv activated
(`source .venv/bin/activate`). The venv already exists with dev + ui extras
installed. Node 20 is installed via nvm: `source ~/.nvm/nvm.sh` first if
`node --version` does not show v20.

```
source .venv/bin/activate
pytest -m "not slow"          # fast suite, offline (77 pass, 2 skip)
ruff check . && mypy          # lint + strict types over src/ and tools/
python tools/run_eval.py      # deterministic eval, ~3s, no key needed
```

Live model runs need `GROQ_API_KEY` in `.env` (free tier, 8,000 TPM):

```
python tools/run_eval.py --model
python tools/run_eval.py --model --held-out --resume evals/runs/final.json
pytest -m llm
```

Web UI: the API runs on Node-free Python, but **building the client needs
Node >= 20** (Tailwind v4's `@tailwindcss/oxide` native binary refuses Node
18 and npm silently skips it, so `npm run build` fails with "Cannot find
native binding"). Use nvm: `nvm install 20 && nvm use 20`, then:

```
./run_ui.sh                # build client if needed + serve on http://127.0.0.1:8000
./run_ui.sh --rebuild      # force a client rebuild first
```

Manually, the same thing is:

```
cd ui/web && npm install && npm run build
uvicorn ui.api.app:app --port 8000 --workers 1
```

`--workers 1` is mandatory: `interrupt()` resume must reach the same
in-memory checkpointer. Dev mode: `npm run dev` (port 5173, proxies `/api`).

Type-check the UI separately (it is deliberately not in mypy's `files`):
`mypy ui/api --ignore-missing-imports`.

## Things not present in this copy

- `data/raw/` holds only `SOURCES.md`. The 500 MB BPIC 2019 CSV is only
  needed for `pytest -m slow` or re-running `docket.derive`; see SOURCES.md
  for the download URL and checksums.
- `evals/runs/` (live-run resume files) is created on first `--resume` use.
- `.gitignore` excludes `.env`, `.venv`, `node_modules`, `dist`. Never commit `.env`.
- CI is `.github/workflows/ci.yml`: ruff, mypy, `pytest -m "not slow"`,
  `run_eval.py`, manifest verification. It installs only the dev lockfile.
