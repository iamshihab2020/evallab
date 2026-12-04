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
│   └── workflows/                 # (placeholder, .gitkeep)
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
│   │   │   └── versions/          # 6 migrations: 0001_initial … 0006_dimensions_and_tokens
│   │   ├── src/
│   │   │   ├── main.py            # App entrypoint: routers, CORS, lifespan (auto-seed)
│   │   │   ├── config.py          # Pydantic Settings (env vars)
│   │   │   ├── db.py              # Async engine + session factory
│   │   │   ├── deps.py            # verify_api_key dependency
│   │   │   ├── models.py          # SQLAlchemy ORM models (8 tables)
│   │   │   ├── schemas.py         # Pydantic request/response schemas
│   │   │   ├── routes/            # HTTP endpoints (one module per resource)
│   │   │   │   ├── health.py  test_sets.py  test_cases.py  agents.py
│   │   │   │   ├── runs.py    calibration.py  usage.py  seeds.py  debug.py
│   │   │   ├── services/          # Business logic (no HTTP concerns)
│   │   │   │   ├── runner.py       # Orchestrates a full eval run
│   │   │   │   ├── llm.py          # Groq client: rate limiter + retries
│   │   │   │   ├── judge.py        # LLM-as-judge scoring (4 dimensions)
│   │   │   │   ├── stats.py        # Aggregate stats over case results
│   │   │   │   ├── clustering.py   # Group failures into themes (LLM)
│   │   │   │   ├── diff_analyzer.py# "Explain the difference" between runs (LLM)
│   │   │   │   ├── calibration.py  # Cohen's κ + confusion matrix (human vs judge)
│   │   │   │   ├── pricing.py      # Token → USD cost estimate
│   │   │   │   └── exporter.py     # Markdown export of a run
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
  under `/api/v1`, and defines a **lifespan** hook that on startup (1) auto-seeds
  the three demo datasets (idempotent) and (2) heals orphaned/stuck runs.
- **`config.py`** — `pydantic-settings` reads `DATABASE_URL`, `GROQ_API_KEY`,
  `EVALLAB_API_KEY`, `CORS_ORIGINS` from `.env`.
- **`db.py`** — Async SQLAlchemy engine (`create_async_engine`) + `async_sessionmaker`.
- **`deps.py`** — `verify_api_key`: no-op when `EVALLAB_API_KEY` is unset (local
  dev), otherwise enforces the `X-API-Key` header.

**Data model (`models.py`)** — 8 tables, all UUID PKs, all timestamps `timestamptz`:

| Model            | Purpose                                                                            |
| ---------------- | ---------------------------------------------------------------------------------- |
| `TestSet`        | Named collection of cases; optional `domain_context`                               |
| `TestCase`       | One input + `expected_behavior` + optional category, ordered by `position`         |
| `Agent`          | A prompt + model + temperature + max_tokens                                        |
| `AgentVersion`   | **Immutable** snapshot of an agent's prompt fields; runs pin to a version          |
| `Run`            | One execution of an agent vs a test set; tracks status/progress/`failure_clusters` |
| `CaseResult`     | Per-case agent output + judge score + 4 dimension scores + token counts            |
| `HumanScore`     | Manual 1–5 score on a `CaseResult` for judge calibration                           |
| `CompareInsight` | Cached LLM explanation of why two runs differ (keyed by run pair)                  |

**Routes (`routes/`)** — REST endpoints, one module per resource:

- `health` — `/health` liveness (also the wake-up probe).
- `test_sets` / `test_cases` — CRUD for sets and their cases (incl. bulk add).
- `agents` — CRUD + `/{id}/versions` (edits mint a new version).
- `runs` — **start a run**, list, get detail, `/compare`, `/compare/explain`,
  `/{id}/cluster-failures`, `/{id}/export` (Markdown), delete.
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
  the **`RateLimiter`** (trailing-60s token bucket, **28 RPM**), 429 retry with
  exponential backoff (1/2/4/8s, 4 attempts), `call_llm` / `call_llm_json` (JSON
  mode with parse-retry), and per-call token-usage extraction.
- **`judge.py`** — LLM-as-judge. Scores a response 1–5 on **accuracy,
  completeness, tone, safety** plus a derived overall, returning structured JSON
  with reasoning. Injects optional domain context.
- **`stats.py`** — Aggregates `CaseResult` rows into distributions, per-category
  stats, worst cases, token/cost rollups (over successful cases only).
- **`clustering.py`** — Groups low-scoring cases into named failure themes.
- **`diff_analyzer.py`** — Generates the prose "explain the difference" insight.
- **`calibration.py`** — Cohen's κ, percent agreement, 5×5 confusion matrix.
- **`pricing.py`** — Per-model token→USD rates (Groq pricing; unknown models → $0).
- **`exporter.py`** — Renders a completed run as Markdown.

**Migrations (`alembic/versions/`)** — schema evolves across 6 numbered
migrations, from `0001_initial_schema` through `0006_dimensions_and_tokens`
(adding AI insights, human scores, agent versions, domain context, and
per-dimension scores + token tracking).

### Frontend (Next.js 16 — `apps/web/src`)

- **`app/`** — File-based App Router. Each primitive has list / new / detail
  pages: `test-sets`, `agents`, `runs` (+ a `[id]/calibrate` page), plus
  `compare` for diffing two runs, `studies` for judge studies and a home
  `page.tsx`.
- **`lib/api.ts`** — Central `fetch` wrapper: prefixes `NEXT_PUBLIC_API_BASE_URL`,
  sets JSON content type (skips for FormData), injects the `X-API-Key` header
  when `NEXT_PUBLIC_API_KEY` is set, and throws a typed `ApiError` on non-2xx.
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
  the result in `CompareInsight`.
- **Failure clustering** → `POST /runs/{id}/cluster-failures` runs
  `clustering.py`, stores themes on `Run.failure_clusters`.
- **Calibration** (`runs/[id]/calibrate`) → human scores saved via
  `calibration` routes; `GET /runs/{id}/calibration` returns Cohen's κ + a 5×5
  confusion matrix from `calibration.py`.
- **Cost tracking** → token counts captured per call → rolled up by `stats.py`
  and surfaced via `usage/today` in the nav **quota meter**.
- **Seeding** → on every backend cold start, `seeds/load_all.py` idempotently
  loads SMS Support, Code Review, and Mental Health demo datasets.

### Config / auth flow

- Backend reads `.env` via `config.py`. If `EVALLAB_API_KEY` is set, `deps.verify_api_key`
  guards requests; the frontend mirrors the key as `NEXT_PUBLIC_API_KEY` and
  `lib/api.ts` sends it. Locally both are blank → auth is a no-op.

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
| LLM provider  | **Groq** — `llama-3.3-70b-versatile` for both agent and judge                |

**Free-tier constraints that shape the design:** Groq 30 RPM / 6k TPM / 1k RPD
(runner self-caps at 28 RPM with retries); Render cold starts; Neon auto-suspend.

---

## 5. How to Run This Project

> **Monorepo, two processes:** the FastAPI backend (`apps/api`) and the Next.js
> frontend (`apps/web`) run separately. You need a Postgres database (Neon) and a
> Groq API key — both free, no credit card.

### Prerequisites — what's installed vs. missing on this machine

| Tool         | Needed for       | Status here                                 |
| ------------ | ---------------- | ------------------------------------------- |
| Node.js      | frontend         | ✅ v24.15.0                                 |
| pnpm         | frontend         | ✅ 11.0.9                                   |
| Python ≥3.11 | backend          | ✅ 3.14 on PATH (uv manages its own anyway) |
| **`uv`**     | backend deps/run | ❌ **not installed — install it first**     |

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
uv run alembic upgrade head   # apply the 6 migrations
uv run uvicorn src.main:app --reload   # → http://localhost:8000
```

On first boot the lifespan hook auto-seeds the three demo datasets. Verify with
`http://localhost:8000/api/v1/health` and the interactive docs at
`http://localhost:8000/docs`.

### Frontend — `apps/web` (new terminal)

```bash
cd apps/web
cp .env.local.example .env.local   # defaults already point at localhost:8000
pnpm install
pnpm dev                           # → http://localhost:3000
```

Open **http://localhost:3000**.

### Tests (optional)

```bash
cd apps/api && uv run pytest        # backend unit tests
cd apps/web && pnpm lint            # frontend lint
```

---

## 6. Do We Need a `.env`? — Yes (and they're missing)

Neither env file exists yet — **you must create both before the app will run.**

| File                  | Status     | Action                                               |
| --------------------- | ---------- | ---------------------------------------------------- |
| `apps/api/.env`       | ❌ missing | `cp apps/api/.env.example apps/api/.env` and fill in |
| `apps/web/.env.local` | ❌ missing | `cp apps/web/.env.local.example apps/web/.env.local` |

### Backend `.env` (`apps/api/.env`)

| Var               | Required?              | Notes                                                                                                              |
| ----------------- | ---------------------- | ------------------------------------------------------------------------------------------------------------------ |
| `DATABASE_URL`    | **yes**                | Neon connection string. **Rewrite the scheme** to `postgresql+asyncpg://` — SQLAlchemy refuses to start otherwise. |
| `GROQ_API_KEY`    | **yes** (to run evals) | Free key from <https://console.groq.com>. Without it, agent/judge calls fail (the app still boots).                |
| `EVALLAB_API_KEY` | no (local)             | Leave blank locally → auth is a no-op. Set in production.                                                          |
| `CORS_ORIGINS`    | yes                    | Comma-separated; keep `http://localhost:3000` for dev.                                                             |

### Frontend `.env.local` (`apps/web/.env.local`)

| Var                        | Required?  | Notes                                                                    |
| -------------------------- | ---------- | ------------------------------------------------------------------------ |
| `NEXT_PUBLIC_API_BASE_URL` | yes        | `http://localhost:8000` locally (the example default).                   |
| `NEXT_PUBLIC_API_KEY`      | no (local) | Leave blank locally; in prod must equal the backend's `EVALLAB_API_KEY`. |

**Minimum to get running locally:** a Neon `DATABASE_URL` (with the asyncpg
scheme) and a `GROQ_API_KEY` in `apps/api/.env`. The frontend example file works
as-is for local dev.
