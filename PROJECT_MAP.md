# EvalLab — Project Architecture Map

> A web app for evaluating LLM outputs systematically. Define **test sets** and
> **agents**, **run** an agent against a test set scored by an LLM-as-judge, and
> **compare** two runs to see what improved or regressed. Ship prompts with
> numbers, not vibes.

This document maps the _existing_ codebase: the layout, the core modules, how
data flows through the system, and the tech stack. For the authoritative build
plan see [SPEC.md](./.github/SPEC.md); for how-to-work conventions see
[CLAUDE.md](./CLAUDE.md).

---

## 1. Directory Tree

```
evallab/
├── CLAUDE.md                      # How-to-work guidance for Claude Code
├── README.md                      # Public overview + local/deploy instructions
├── LICENSE                        # All rights reserved (portfolio)
├── render.yaml                    # Render IaC for the backend service
├── .github/
│   ├── SPEC.md                    # Authoritative build plan / schemas / API design
│   └── workflows/ci.yml           # Lint, types, tests, migration up/down/up, web build
├── plans/                         # Phase-by-phase implementation plans (phase-1..7)
│
├── apps/
│   ├── api/                       # ── BACKEND: FastAPI + SQLAlchemy + Alembic ──
│   │   ├── pyproject.toml         # Python deps (managed by uv)
│   │   ├── uv.lock
│   │   ├── alembic.ini
│   │   ├── .env.example           # Backend env template (copy → .env)
│   │   ├── alembic/
│   │   │   ├── env.py
│   │   │   └── versions/          # 16 migrations: 0001_initial … 0016_agent_endpoint
│   │   ├── src/
│   │   │   ├── main.py            # App entrypoint: routers, CORS, lifespan (auto-seed)
│   │   │   ├── config.py          # Pydantic Settings (env vars)
│   │   │   ├── db.py              # Async engine + session factory
│   │   │   ├── deps.py            # verify_api_key: owner key + public-read mode
│   │   │   ├── models.py          # SQLAlchemy ORM models (14 tables)
│   │   │   ├── schemas.py         # Pydantic request/response schemas
│   │   │   ├── routes/            # HTTP endpoints (one module per resource)
│   │   │   │   ├── health.py  auth.py  test_sets.py  test_cases.py  agents.py
│   │   │   │   ├── runs.py  rubrics.py  calibration.py  studies.py
│   │   │   │   ├── imports.py  swaps.py  retirements.py  usage.py
│   │   │   │   ├── seeds.py  debug.py
│   │   │   ├── services/          # Business logic (no HTTP concerns)
│   │   │   │   ├── runner.py       # Orchestrates a full eval run
│   │   │   │   ├── llm.py          # Groq or endpoint client: rate limiters + retries
│   │   │   │   ├── endpoints.py    # A custom endpoint and the checks on its address
│   │   │   │   ├── keyvault.py     # Endpoint keys, in memory for one run
│   │   │   │   ├── judge.py        # LLM-as-judge scoring (4 dimensions)
│   │   │   │   ├── stats.py        # Aggregate stats over case results
│   │   │   │   ├── clustering.py   # Group failures into themes (LLM)
│   │   │   │   ├── diff_analyzer.py# "Explain the difference" between runs (LLM)
│   │   │   │   ├── calibration.py  # Cohen's κ + confusion matrix (human vs judge)
│   │   │   │   ├── pricing.py      # Token → USD cost estimate
│   │   │   │   ├── importer.py     # Parse and check an import file
│   │   │   │   ├── snapshots.py    # Frozen copies of a test set's cases
│   │   │   │   ├── swap_verdict.py # Safe / not safe / not enough data
│   │   │   │   ├── swap_report.py  # A swap's report: canonical JSON, hash, verify
│   │   │   │   ├── slices.py       # A swap split by case category
│   │   │   │   ├── judge_trust.py  # A swap's judge against human labels
│   │   │   │   ├── planner.py      # Paired cases a tolerance needs
│   │   │   │   ├── checks.py       # Judge-free checks on one output
│   │   │   │   ├── drift.py        # How two runs' checks differ
│   │   │   │   ├── retirements.py  # The retirement list and what it hits
│   │   │   │   └── exporter.py     # Markdown export of a run
│   │   │   ├── data/
│   │   │   │   ├── retirements.json# Model retirements, kept by hand
│   │   │   │   └── README.md       # Its fields and the monthly upkeep
│   │   │   └── seeds/              # Demo datasets (idempotent loaders)
│   │   │       ├── sms_support_v1.py  code_review_v1.py
│   │   │       ├── mental_health_v1.py  load_all.py
│   │   └── tests/                 # pytest suite (runner, judge, stats, pricing, …)
│   │
│   └── web/                       # ── FRONTEND: Next.js 16 (App Router) ──
│       ├── package.json           # Node deps (managed by pnpm)
│       ├── next.config.ts  tsconfig.json  components.json  eslint.config.mjs
│       ├── .env.local.example     # Frontend env template (copy → .env.local)
│       └── src/
│           ├── app/               # App Router routes (file-based)
│           │   ├── page.tsx                  # Home
│           │   ├── layout.tsx  globals.css
│           │   ├── test-sets/  (list, new, [id])
│           │   ├── agents/     (list, new, [id])
│           │   ├── runs/       (list, new, [id], [id]/calibrate)
│           │   ├── compare/                  # Diff two runs
│           │   └── studies/    (list, [id])  # Judge studies
│           ├── components/        # React components
│           │   ├── ui/            # shadcn/ui primitives on Animate UI (dialog, select…)
│           │   ├── lab/           # Custom themed primitives (badge, button, card)
│           │   ├── landing/       # Home page: sign-test demo, live study, explore
│           │   ├── study/         # Agreement matrix, κ forest plot, hypotheses
│           │   ├── nav.tsx  quota-meter.tsx  wake-up-banner.tsx
│           │   ├── row-link.tsx  skeleton.tsx  segmented-control.tsx
│           │   ├── agent-form.tsx  featured-comparison.tsx  tour.tsx …
│           └── lib/
│               ├── api.ts         # fetch wrapper (injects X-API-Key)
│               ├── types.ts       # Shared TS types (mirror backend schemas)
│               ├── format.ts  download.ts  utils.ts
```

---

## 2. Core Components

### Backend (FastAPI — `apps/api/src`)

**App wiring**

- **`main.py`** — Creates the `FastAPI` app, registers CORS, mounts all routers
  under `/api/v1`, and defines a **lifespan** hook that on startup (1) reads
  and checks the retirement list, so a malformed entry stops the API, (2)
  auto-seeds the three demo datasets (idempotent) and (3) heals orphaned/stuck
  runs.
- **`config.py`** — `pydantic-settings` reads `DATABASE_URL`, `GROQ_API_KEY`,
  `EVALLAB_API_KEY`, `EVALLAB_PUBLIC_READ`, `CORS_ORIGINS` from `.env`.
  `DEFAULT_MODEL` is the model new agents and judges start on.
- **`db.py`** — Async SQLAlchemy engine (`create_async_engine`) + `async_sessionmaker`.
- **`deps.py`** — `verify_api_key`: no-op when `EVALLAB_API_KEY` is unset (local
  dev). Otherwise the `X-API-Key` header must be the owner key, except that with
  `EVALLAB_PUBLIC_READ=true` read-only requests (GET) need no key. The API
  refuses to start with public read on and an empty key.

**Data model (`models.py`)** — 14 tables, all UUID PKs, all timestamps `timestamptz`:

| Model             | Purpose                                                                                                                                                                      |
| ----------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `TestSet`         | Named collection of cases; optional `domain_context`                                                                                                                         |
| `TestCase`        | One input + `expected_behavior` + optional category, ordered by `position`                                                                                                   |
| `Agent`           | A prompt + model + temperature + max_tokens; or, with `kind = external`, a label for imported outputs that is never called                                                   |
| `AgentVersion`    | **Immutable** snapshot of an agent's prompt fields; runs pin to a version                                                                                                    |
| `Run`             | One execution of an agent vs a test set; tracks status/progress/`failure_clusters`; `origin` says whether outputs were produced here, re-judged or imported; pins a snapshot |
| `CaseResult`      | Per-case agent output + judge score + 4 dimension scores + token counts                                                                                                      |
| `HumanScore`      | Manual 1–5 score on a `CaseResult` for judge calibration                                                                                                                     |
| `CompareInsight`  | Cached LLM explanation of why two runs differ (keyed by run pair)                                                                                                            |
| `JudgeRubric`     | Append-only versions of the judge's rubric text; every run pins one                                                                                                          |
| `Study`           | A named set of runs compared as raters (judge against judge, judge against human)                                                                                            |
| `StudyRun`        | Link row: which runs a study pins, and each one's role                                                                                                                       |
| `TestSetSnapshot` | Frozen copy of a test set's cases and domain context, with a content hash. Every run pins one                                                                                |
| `ImportedOutput`  | An output supplied in an import file, kept so a retry can judge it again                                                                                                     |
| `Swap`            | A stored decision: can the candidate run's model replace the baseline's, within a tolerance. Pins both runs                                                                  |

**Routes (`routes/`)** — REST endpoints, one module per resource:

- `health` — `/health` liveness (also the wake-up probe); reports whether a key
  is required, whether public read is on, and whether custom endpoints (and
  private ones) are allowed.
- `auth` — `POST /auth/check`: 204 when the presented owner key is right.
- `test_sets` / `test_cases` — CRUD for sets and their cases (incl. bulk add).
  A set can carry an `output_schema`; a keyword outside the supported subset is
  refused when it is saved.
- `agents` — CRUD + `/{id}/versions` (edits mint a new version).
- `runs` — **start a run** (optionally calling the agent at an
  OpenAI-compatible `endpoint`), list, get detail, `/compare`,
  `/compare/explain`, `/drift` (how the two runs' outputs differ, no judge),
  `/{id}/cluster-failures`, `/{id}/export` (Markdown), `/{id}/retry` (errored
  or missing cases only; an endpoint run needs its key again),
  `/{id}/rejudge` (score stored outputs with another judge), `/{id}/replay`
  (a run's inputs through a candidate model, as a new run on the same frozen
  cases, judge and rubric), delete. A Groq model past its date on the
  retirement list is refused as an agent, a candidate or a judge; a run's
  detail lists its agent and judge models that are on the list.
- `rubrics` — list, read and append judge rubric versions.
- `studies` — create, list, read and delete judge studies.
- `imports` — `POST /imports`: a JSONL or CSV file with both models' outputs
  becomes a test set, a snapshot and two runs that only the judge scores.
- `retirements` — `GET /retirements`: the retirement list, how long since it
  was checked, and the entries some agent's model or some run's judge falls
  under, with each agent's latest usable run and any run on the replacement
  that could pair with it.
- `swaps` — create, list, read and delete swaps. Creating one decides it once and
  stores the result with its `report_hash`; the runs it pins cannot be deleted or
  retried. `/{id}/export?format=json` sends the hashed bytes, `/{id}/verify`
  rebuilds the result from stored scores and compares. A swap's result also
  splits its cases by category (`slices`). `/{id}/judge-trust` measures the
  judge against human labels, read live. `GET /plan` says, before
  a swap, how many paired cases a tolerance needs, measuring the agreement from
  two runs when both are given.
- `calibration` — set/delete a human score, `GET /runs/{id}/calibration` (κ + matrix).
- `usage` — `GET /today`: token/cost spend vs Groq's daily quota.
- `seeds` — manually (re)load demo datasets.
- `debug` — `/test-prompt`: one-off prompt run for experimentation.

**Services (`services/`)** — pure business logic, no HTTP:

- **`runner.py`** — The orchestrator. `execute_run()` loads the pinned agent
  version + test cases, fans out cases through an `asyncio.Semaphore`
  (`MAX_CONCURRENT_CASES = 5`), and for each case calls the agent then the judge.
  **Per-case errors are isolated** (`errored=True`) — they never fail the whole run.
- **`llm.py`** — Groq wrapper via the OpenAI SDK (`base_url=api.groq.com`). Houses
  the **`RateLimiter`** (trailing-60s token bucket, **28 RPM**), retries on 429,
  5xx, timeouts and connection errors (jittered exponential backoff, honours
  `Retry-After`, 4 attempts), `call_llm` / `call_llm_json` (JSON mode with
  parse-retry), and per-call token-usage extraction. Given an `Endpoint`,
  `call_llm` calls that address instead, under its own limiter (one per address
  and key), with redirects off and a client that is closed after each call.
- **`endpoints.py`** — A custom OpenAI-compatible endpoint (`Endpoint`: address,
  key, requests per minute; the key never in a repr) and the checks on its
  address: https, no user name, query or fragment, and a host that resolves only
  to public addresses (`ALLOW_PRIVATE_ENDPOINTS` lifts the last). Hashed as
  provider `custom:<host[:port]>`.
- **`keyvault.py`** — Holds an endpoint's key in memory, keyed by run id, until
  the runner drops it when the run ends. Nothing is stored.
- **`judge.py`** — LLM-as-judge. Scores a response 1–5 on **accuracy,
  completeness, tone, safety** plus a derived overall, returning structured JSON
  with reasoning. Injects optional domain context.
- **`stats.py`** — Aggregates `CaseResult` rows into distributions, per-category
  stats and worst cases over successful cases; token and cost rollups span
  every result, so agent spend counts even when the judge errored.
- **`clustering.py`** — Groups low-scoring cases into named failure themes.
- **`diff_analyzer.py`** — Generates the prose "explain the difference" insight.
- **`calibration.py`** — Cohen's κ (unweighted and quadratic-weighted) with a
  bootstrap interval, percent agreement, 5×5 confusion matrix.
- **`significance.py`** — Exact sign test on pass/fail flips between two runs.
- **`study.py`** — Agreement between every pair of raters in a study, with
  intervals and an equivalence margin.
- **`manifest.py`** — The ten-field run config and its sha256 hash. The tenth
  field is the run's snapshot, so a matching hash means the same cases too.
- **`snapshots.py`** — Freezes a test set's cases and hashes their contents.
- **`importer.py`** — Parses and checks an import file (both formats, limits).
- **`swap_verdict.py`** — The paired pass-rate difference with a bootstrap
  interval, tested against a tolerance; a zero-failure guard stops it calling a
  small sample safe.
- **`swap_report.py`** — Builds a swap's result from stored data (every case's
  scores, the pinned runs and snapshot), hashes its canonical JSON, and verifies
  a stored report by rebuilding it.
- **`slices.py`** — Splits a swap's paired cases by their frozen category
  ("Billing" and "billing" are one): counts, pass-rate difference and, from 10
  cases, an interval made like the swap's. Stored in the result; no verdict per
  category.
- **`judge_trust.py`** — Measures a swap's judge against human labels on the
  swap's own outputs: weighted κ, TPR and TNR, each side's pass rate corrected
  for the judge's errors (Rogan–Gladen), one joint bootstrap over cases, and a
  gate that withholds the verdict until enough labels agree. Read live, never
  stored or hashed.
- **`planner.py`** — How many paired cases a tolerance needs for an equally good
  candidate to come out safe 8 times in 10, and the smallest tolerance a number
  of cases can confirm. Matches the verdict's own rules (its minimum case count
  and zero-failure bound); a measured agreement carries a Wilson interval.
- **`checks.py`** — Measures one output without a model: length, markdown
  (tables, headings, lists, code blocks), valid JSON, the test set's schema,
  refusal phrases, a tool call written as JSON, and cut-off at the token
  limit. Stored on `case_results.checks` as a cache, recomputed on read when
  missing, made by older rules or against another schema.
- **`drift.py`** — Compares two runs' checks case by case: the paired
  difference with a bootstrap interval, flagged past a size floor (and, for
  yes/no checks, the exact sign test). Descriptive; never touches a verdict.
- **`pricing.py`** — Per-model token→USD rates (Groq pricing). `is_priced` says
  whether a call has a known rate; one without (an unknown model, or any call
  to a custom endpoint) makes a run's cost unknown, never $0.
- **`retirements.py`** — Reads `data/retirements.json` once and checks it
  strictly (every entry needs a source and a check date; dates are
  `YYYY-MM-DD`; unknown keys and duplicates are refused). Matches on provider
  and exact model string; an import with no provider matches on the string
  alone and says so. Day counts are UTC days, and a model counts as retired
  from its date on. Groq refusals read it through `retired_on_groq`.
- **`exporter.py`** — Renders a completed run as Markdown.

**Migrations (`alembic/versions/`)** — schema evolves across 16 numbered
migrations, from `0001_initial_schema` through `0016_agent_endpoint`
(adding AI insights, human scores, agent versions, domain context,
per-dimension scores and token tracking, judge rubrics, the run config hash,
re-judge links, studies, one result per case, imports and snapshots, and the
re-hash that pins every run to its cases, swaps, output checks with a
test set's output schema, and the address a run's agent was called at).

### Frontend (Next.js 16 — `apps/web/src`)

- **`app/`** — File-based App Router. Each primitive has list / new / detail
  pages: `test-sets`, `agents`, `runs` (+ a `[id]/calibrate` page), plus
  `compare` for diffing two runs, `studies` for judge studies and a home
  `page.tsx`.
- **`lib/api.ts`** — Central `fetch` wrapper: prefixes `NEXT_PUBLIC_API_BASE_URL`,
  sets JSON content type (skips for FormData), sends the `X-API-Key` header
  when an owner key is stored for the tab, and throws a typed `ApiError` on
  non-2xx.
- **`lib/owner-key.ts`** / **`lib/use-access.ts`** — The owner key in
  `sessionStorage`, and a hook that says whether the app is read-only.
- **`lib/use-debounced.ts`** — A value once it has stopped changing; keeps
  typed inputs from firing a request per keystroke.
- **`lib/types.ts`** — TypeScript mirrors of the backend Pydantic schemas.
- **`components/ui/`** — shadcn/ui primitives (button, table, dialog, select,
  slider, tooltip, …). The Radix-based ones import from
  `@animate-ui/react/primitives/radix-ui`, which has the same API with the
  open, close and slide motion built in. **`components/lab/`** — custom themed
  wrappers; `lab/button.tsx` adds the press animation to every button.
- Shared page pieces: `page-header.tsx`, `row-link.tsx` (the rows of every
  index page, real links that press), `skeleton.tsx` (list and detail loading
  placeholders), `query-error.tsx` (a failed load with a retry),
  `segmented-control.tsx`, `stat-strip.tsx`, `empty-state.tsx`.
- Notable feature components: **`wake-up-banner.tsx`** (Render cold-start notice),
  **`quota-meter.tsx`** (daily Groq spend pill), `nav.tsx`, `agent-form.tsx`,
  `featured-comparison.tsx`, `tour.tsx`, and
  **`landing/sign-test-demo.tsx`** (the interactive sign test on the home page).
  Swaps use `swap-verdict.tsx` (badge, sentence, interval bar),
  `swap-report.tsx` (hash, download and verify), `swap-slices.tsx` ("Where it
  changed": the categories and the flipped cases, with failure themes) and
  `swap-planner.tsx` (the case planner on the form and its note on the report).
  Compare shows `drift-table.tsx` (behaviour drift between the two runs).
  `case-compare-dialog.tsx` is the side-by-side case view both use.
  `judge-trust.tsx` holds the swap page's "Judge trust" card and the
  "Verdict withheld" state of its verdict. `endpoint-fields.tsx` is the base
  URL, key and requests-per-minute fields a run, a replay and a retry share;
  `replay-dialog.tsx` replays a run against a candidate, and opens filled in
  from a `?replay=<model>` link. `retirement-notice.tsx` shows a model's
  retirement on the agents list, an agent's page and a run's page, with the
  next step towards a swap to the replacement (`lib/retirements.ts` holds the
  query and the 90-day and 30-day rules); it is built on the shadcn `Alert`.
- **Design tokens** live in `app/globals.css`: colours for both themes, the
  `--better` / `--worse` pair every delta reads, and the `.eyebrow`,
  `.font-display`, `.fade-up` and `.skeleton` utilities. Fonts (IBM Plex Sans,
  Serif and Mono) are loaded in `app/layout.tsx`.
- **Motion** is set up once in `motion-provider.tsx`: it follows the OS
  reduced-motion setting, and `tempo` there speeds up or slows down every
  Animate UI animation at once. Hand-written motion takes its springs and
  durations from `@animate-ui/react/utils/motion`.
- **State/data:** TanStack Query v5 (`query-provider.tsx`); forms via React Hook
  Form + Zod; toasts via Sonner; theming via `next-themes`.

---

## 3. Data / File Flow

### The core evaluation loop

```
                        ┌──────────────────────────────────────────────┐
  Browser (Next.js)     │  FastAPI (apps/api)                           │
  ──────────────────    │  ──────────────────                          │
  Pages in app/         │                                              │
        │               │                                              │
        │ fetch via      │   routes/*  ── validate (schemas.py) ──┐      │
        │ lib/api.ts ───────────────────────────────────────────►│      │
        │ (X-API-Key)    │                                        ▼      │
        │               │                              services/ (logic) │
        ▼               │                                        │      │
  TanStack Query cache  │                       db.py (async SQLAlchemy) │
                        │                                        │      │
                        └────────────────────────────────────────┼──────┘
                                                                  ▼
                                                         PostgreSQL (Neon)
```

### Starting a run (the central workflow)

1. User picks a **test set** + **agent** on `runs/new` → `POST /api/v1/runs`.
2. `routes/runs.py` creates a `Run` (status `pending`), **pins the current
   `AgentVersion`**, and kicks off `services/runner.execute_run()` in the
   background. The endpoint returns immediately; the frontend polls run status.
3. **`runner.execute_run()`**:
   - Loads the test set's cases + the _pinned_ agent version (immutable prompt).
   - Sets `status=running`, fans cases out under a 5-way semaphore.
   - **Per case:** `llm.call_llm()` → agent output, then
     `judge.judge_response()` → 1–5 scores across 4 dimensions + reasoning.
     Both calls go through the **28-RPM rate limiter** with 429 backoff.
   - Writes a `CaseResult` per case (output, scores, latency, token counts).
     A throwing case is marked `errored` and the run continues.
   - On finish, sets `status=completed`.
4. The run detail page (`runs/[id]`) reads results via `GET /runs/{id}`, with
   stats computed by **`services/stats.py`** (distribution, per-category,
   worst cases, cost).

### Secondary flows

- **Compare** (`compare` page) → `GET /runs/compare` diffs two runs; _Explain the
  difference_ → `POST /runs/compare/explain` runs `diff_analyzer.py` and caches
  the result in `CompareInsight`. Its _Behaviour drift_ table
  (`components/drift-table.tsx`) reads `GET /runs/drift`.
- **Failure clustering** → `POST /runs/{id}/cluster-failures` runs
  `clustering.py`, stores themes on `Run.failure_clusters`.
- **Calibration** (`runs/[id]/calibrate`) → human scores saved via
  `calibration` routes; `GET /runs/{id}/calibration` returns Cohen's κ + a 5×5
  confusion matrix from `calibration.py`.
- **Cost tracking** → token counts captured per call → rolled up by `stats.py`
  and surfaced via `usage/today` in the nav **quota meter**.
- **Seeding** → on every backend cold start, `seeds/load_all.py` idempotently
  loads SMS Support, Code Review, and Mental Health demo datasets.
- **Retirement watch** → `GET /retirements` matches `data/retirements.json`
  against agents and judges. A retiring agent's "Start a swap" pairs its latest
  run with a run on the replacement if one exists; otherwise it opens that run
  with the replay dialog filled in, or, when this server cannot call the
  replacement, the import page.

### Config / auth flow

- Backend reads `.env` via `config.py`. If `EVALLAB_API_KEY` is set, `deps.verify_api_key`
  guards requests. The owner types the key into the app's sign-in dialog and
  `lib/api.ts` sends it; it is never in the frontend env. Locally the key is
  blank → auth is a no-op.

---

## 4. Technology & Dependencies

### Backend (`apps/api/pyproject.toml`, Python ≥3.11, managed by `uv`)

| Area          | Library                                                             |
| ------------- | ------------------------------------------------------------------- |
| Web framework | **FastAPI** ≥0.115                                                  |
| ASGI server   | **uvicorn[standard]** ≥0.32                                         |
| ORM           | **SQLAlchemy 2.0** (async) + **asyncpg** (Postgres driver)          |
| Migrations    | **Alembic** ≥1.14                                                   |
| Settings      | **pydantic-settings** ≥2.6                                          |
| LLM client    | **openai** SDK ≥1.55 (pointed at Groq's OpenAI-compatible endpoint) |
| Uploads       | python-multipart                                                    |
| Dev/quality   | mypy (strict), ruff, pytest + pytest-asyncio                        |

### Frontend (`apps/web/package.json`, managed by `pnpm`)

| Area               | Library                                                                |
| ------------------ | ---------------------------------------------------------------------- |
| Framework          | **Next.js 16** (App Router) + **React 19**                             |
| Language           | **TypeScript 5**                                                       |
| Styling            | **TailwindCSS 4** + tw-animate-css, IBM Plex via `next/font`           |
| UI primitives      | **shadcn/ui** on **Radix UI**, lucide-react icons, CVA, tailwind-merge |
| Data fetching      | **TanStack Query v5** (+ devtools)                                     |
| Forms / validation | **React Hook Form** + **Zod** (`@hookform/resolvers`)                  |
| Motion             | **Animate UI** (`@animate-ui/react`) on **Motion** 14                  |
| Misc               | next-themes, sonner (toasts)                                           |

### Infrastructure / hosting

| Layer         | Service                                                                      |
| ------------- | ---------------------------------------------------------------------------- |
| Database      | **PostgreSQL** on **Neon** (free tier; async `postgresql+asyncpg://` scheme) |
| Backend host  | **Render** (free tier; sleeps after 15 min idle — hence the wake-up banner)  |
| Frontend host | **Vercel** (free tier; root dir `apps/web`)                                  |
| LLM provider  | **Groq** — `openai/gpt-oss-120b` for both agent and judge                    |

**Free-tier constraints that shape the design:** Groq 30 RPM / 1k RPD (token limits vary by model)
(runner self-caps at 28 RPM with retries); Render cold starts; Neon auto-suspend.

---

## 5. How to Run This Project

> **Monorepo, two processes:** the FastAPI backend (`apps/api`) and the Next.js
> frontend (`apps/web`) run separately. You need a Postgres database (Neon) and a
> Groq API key — both free, no credit card.

### Prerequisites

| Tool         | Needed for       |
| ------------ | ---------------- |
| Node.js      | frontend         |
| pnpm         | frontend         |
| Python ≥3.11 | backend          |
| `uv`         | backend deps/run |

Install `uv` (Windows PowerShell):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

(Restart the shell afterward so `uv` is on `PATH`.)

### Backend — `apps/api`

```bash
cd apps/api
cp .env.example .env          # then fill DATABASE_URL + GROQ_API_KEY (see §6)
uv sync                       # install deps from uv.lock
uv run alembic upgrade head   # apply the migrations
uv run uvicorn src.main:app --reload --port 8080   # → http://localhost:8080
```

On first boot the lifespan hook auto-seeds the three demo datasets. Verify with
`http://localhost:8080/api/v1/health` and the interactive docs at
`http://localhost:8080/docs`.

### Frontend — `apps/web` (new terminal)

```bash
cd apps/web
cp .env.local.example .env.local   # defaults already point at localhost:8080
pnpm install
pnpm dev                           # → http://localhost:3030
```

Open **http://localhost:3030**. `bash dev.sh` from the repo root starts both.

### Tests (optional)

```bash
cd apps/api && uv run pytest        # backend unit tests
cd apps/web && pnpm lint            # frontend lint
```

---

## 6. Environment files

Both are gitignored. Create each from its example before the app will run.

| File                  | Create with                                          |
| --------------------- | ---------------------------------------------------- |
| `apps/api/.env`       | `cp apps/api/.env.example apps/api/.env` and fill in |
| `apps/web/.env.local` | `cp apps/web/.env.local.example apps/web/.env.local` |

### Backend `.env` (`apps/api/.env`)

| Var                   | Required?              | Notes                                                                                                              |
| --------------------- | ---------------------- | ------------------------------------------------------------------------------------------------------------------ |
| `DATABASE_URL`        | **yes**                | Neon connection string. **Rewrite the scheme** to `postgresql+asyncpg://` — SQLAlchemy refuses to start otherwise. |
| `GROQ_API_KEY`        | **yes** (to run evals) | Free key from <https://console.groq.com>. Without it, agent/judge calls fail (the app still boots).                |
| `EVALLAB_API_KEY`     | no (local)             | The owner key. Leave blank locally → auth is a no-op. Set in production.                                           |
| `EVALLAB_PUBLIC_READ` | no                     | `true` on a public demo: reads need no key, every write needs the owner key.                                       |
| `CORS_ORIGINS`        | yes                    | Comma-separated; keep `http://localhost:3030` for dev.                                                             |

### Frontend `.env.local` (`apps/web/.env.local`)

| Var                        | Required? | Notes                                                  |
| -------------------------- | --------- | ------------------------------------------------------ |
| `NEXT_PUBLIC_API_BASE_URL` | yes       | `http://localhost:8080` locally (the example default). |

There is no API key in the frontend env. Every `NEXT_PUBLIC_*` value ships in
the browser bundle, so the owner types the key into the app's "Owner sign-in"
dialog and it is kept in `sessionStorage` for that tab.

**Minimum to get running locally:** a Neon `DATABASE_URL` (with the asyncpg
scheme) and a `GROQ_API_KEY` in `apps/api/.env`. The frontend example file works
as-is for local dev.
