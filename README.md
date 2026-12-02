# EvalLab

[![CI](https://github.com/iamshihab2020/evallab/actions/workflows/ci.yml/badge.svg)](https://github.com/iamshihab2020/evallab/actions/workflows/ci.yml)

**Stop shipping prompts on vibes.** EvalLab is a self-hosted LLM evaluation harness: define a test set, define a prompt, run it, and get scored, reproducible, comparable results — with an LLM judge you can measure the trustworthiness of.

<!-- Once deployed, replace the line below with your live URL. If you're not deploying, delete it. -->

> **Live demo:** _not yet deployed_ — see [Deploying](#deploying). (On Render's free tier the API sleeps after 15 min idle; first request cold-starts in 30–90 s, and the UI shows a wake-up banner while it does.)

---

## 1. What is EvalLab?

Most teams shipping LLM features evaluate on vibes — eyeball five outputs, "looks good," ship it. Two weeks later something regresses and nobody notices until a customer complains.

EvalLab replaces that with a measurement loop. You write down what _good_ looks like for ~30 real inputs, run a prompt against all of them, and a judge model scores every response 1–5 on four independent dimensions. Change the prompt, run again, and the compare view tells you exactly which cases improved, which regressed, and why.

The part most eval demos skip: **EvalLab also measures the judge.** You hand-score a sample, and it computes Cohen's κ and a 5×5 confusion matrix between your scores and the judge's — so "the judge said 4.2" comes with a number telling you how much that's worth.

### The four primitives

| Primitive    | What it is                                                                                                                                                                                                                                              |
| ------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Test set** | A list of cases. Each has an `input`, an optional `category`, and an `expected_behavior` — a written description of what a good response does. Optionally a `domain_context` that anchors how the judge interprets "tone" and "safety" for this domain. |
| **Agent**    | A prompt configuration under test: `system_prompt` + `model` + `temperature` + `max_tokens`. Editing any of those mints a new immutable **version**.                                                                                                    |
| **Run**      | Executes an agent over every case in a test set, scoring each output with the judge. Pins to an agent version _and_ a judge-rubric version, and records a hash of its full configuration, so a run's inputs stay reproducible forever.                  |
| **Compare**  | Diffs two runs on the same test set and rubric: per-case improved/regressed/unchanged, pass-rate delta, per-dimension delta, which configuration fields changed, plus an LLM-written explanation of the behavioral change.                              |

A 30-case run is 60 LLM calls and takes ~2–3 minutes on Groq's free tier.

---

## 2. Architecture

```text
                          ┌─────────────────────────────┐
                          │  Test Set                   │
                          │  input · expected_behavior  │
                          │  category · domain_context  │
                          └──────────────┬──────────────┘
                                         │
                          ┌──────────────▼──────────────┐
                          │  Prompt / Model Config      │
                          │  PINNED agent_version:      │
                          │  system_prompt · model      │
                          │  temperature · max_tokens   │
                          └──────────────┬──────────────┘
                                         │
                          ┌──────────────▼──────────────┐
                          │  LLM  (agent under test)    │
                          │  rate-limited 28 RPM        │
                          │  retry 429/5xx/timeouts     │
                          │  jittered backoff · 60s cap │
                          │  concurrency capped at 5    │
                          └──────────────┬──────────────┘
                                         │
                          ┌──────────────▼──────────────┐
                          │  Generated Output           │
                          │  + latency_ms + tokens      │
                          └──────────────┬──────────────┘
                                         │
                          ┌──────────────▼──────────────┐
                          │  LLM Judge                  │
                          │  PINNED rubric version      │
                          │  + domain context           │
                          │  temperature 0 · JSON mode  │
                          │  parse → repair retry →     │
                          │  validate → fallback        │
                          └──────────────┬──────────────┘
                                         │
                          ┌──────────────▼──────────────┐
                          │  Scores                     │
                          │  accuracy · completeness    │
                          │  tone · safety → overall    │
                          │  + reasoning + tokens       │
                          └──────────────┬──────────────┘
                                         │
                   ┌─────────────────────┴─────────────────────┐
                   │                                           │
    ┌──────────────▼──────────────┐            ┌───────────────▼──────────────┐
    │  Calibration                │            │  Failure Analysis            │
    │  human scores vs judge      │            │  LLM clusters low scorers    │
    │  Cohen's κ · 5×5 matrix     │            │  by FAILURE MODE, not topic  │
    │  → how much to trust it     │            │  → cached in JSONB           │
    └──────────────┬──────────────┘            └───────────────┬──────────────┘
                   │                                           │
                   └─────────────────────┬─────────────────────┘
                                         │
                          ┌──────────────▼──────────────┐
                          │  Dashboard                  │
                          │  pass rate · distribution   │
                          │  per-dimension · per-category│
                          │  cost · compare · export    │
                          └─────────────────────────────┘
```

### System topology

```text
Next.js 16 (Vercel)  ──HTTP──▶  FastAPI (Render)  ──▶  Groq  (openai/gpt-oss-120b)
   TanStack Query                 async SQLAlchemy 2.0
   polls 2s while running         BackgroundTasks runner
                                          │
                                          ▼
                                  PostgreSQL (Neon)
                                  9 tables · UUID PKs · timestamptz
                                  full prompt/output/token audit trail
```

**Everything is persisted.** For every case: the exact system+user prompt sent to _both_ models, both raw outputs, both latencies, all four token counts, all four dimension scores, the judge's reasoning, and any error. A run is a queryable audit record, not a number.

---

## 3. Screenshots

_Screenshots are pending — the shot list lives in [`docs/screenshots/README.md`](docs/screenshots/README.md)._

<!--
  Hidden until the PNGs exist in docs/screenshots/, so GitHub doesn't render five
  broken images. To restore: capture the five files named below, then delete this
  comment wrapper and the "pending" line above.

### Evaluation dashboard

![Run dashboard — pass rate, per-dimension strip, score distribution, cost KPI](docs/screenshots/01-run-dashboard.png)

Pass rate front and centre, KPI grid (avg score · scored · errored · cost), a per-case dot grid, the four-dimension strip, and score distribution + per-category breakdown side by side.

### Run comparison

![Compare view — pass-rate delta, per-case diff, dimension deltas](docs/screenshots/02-run-comparison.png)

Two runs on the same test set, diffed per case. Pass-rate delta up top, then every shared case sorted by score change, plus per-dimension deltas and an LLM-written explanation of what behaviorally changed between the two prompts.

### Failure clustering

![Failure patterns — low-scoring cases grouped by failure mode](docs/screenshots/03-failure-clustering.png)

Low-scoring cases grouped by *what the agent did wrong*, not by what the user asked about. "Hallucinated policy details" is a fix; "Refund inquiries" is a topic. Cached after the first generation so re-opening costs nothing.

### Judge calibration

![Calibration — Cohen's kappa and 5×5 judge-vs-human confusion matrix](docs/screenshots/04-calibration.png)

Hand-score cases, and EvalLab computes percent agreement, Cohen's κ (with a Landis–Koch interpretation band), and a 5×5 judge × human confusion matrix. The diagonal is agreement; off-diagonal cells show whether the judge systematically over- or under-scores.

### Token & cost tracking

![Cost KPI and daily quota meter](docs/screenshots/05-tokens-cost.png)

Per-call input/output tokens for agent and judge, rolled into a per-run cost estimate at real per-model rates, plus a nav quota pill showing today's spend against the free-tier daily token cap.
-->

---

## 4. Technical highlights

Seven decisions that make this more than a `for` loop around `chat.completions.create()`.

### Rate limiting — two layers, not one

Groq's free tier allows 30 requests/minute. The runner caps itself at **28** via a trailing-60-second token bucket (`RateLimiter` in [`services/llm.py`](apps/api/src/services/llm.py)), so it never _reaches_ the limit — and backs off exponentially when it does anyway.

```python
async def acquire(self) -> None:
    while True:
        async with self._lock:
            now = time.monotonic()
            self._timestamps = [t for t in self._timestamps if t > now - 60.0]
            if len(self._timestamps) < self.rpm:
                self._timestamps.append(now); return
            wait_for = 60.0 - (now - self._timestamps[0]) + 0.01
        await asyncio.sleep(max(wait_for, 0.05))
```

Proactive limiting is what keeps a 30-case run predictable; reactive backoff alone would mean burning retries on 429s.

**Known limitation:** the limiter is a module-level singleton, so the cap holds _per process_. Running two workers would silently double the effective rate. Fixing that means moving the bucket into Postgres or Redis.

### Retries — transient-failure backoff plus a JSON repair loop

`call_llm` makes up to 4 attempts on the _transient_ failure classes — rate limits, timeouts, dropped connections, and provider 5xx — with a jittered 1 → 2 → 4 s ladder (`2**attempt + uniform(0, 0.5)`), so five concurrent cases don't back off in lockstep and collide again. 4xx errors are deliberately not retried: retrying a bad key just spends quota re-failing. The client has a 60 s read / 10 s connect timeout, the SDK's own retries are switched off so attempts can't silently multiply, and every attempt — retries included — takes a rate-limiter slot.

On top of that, `call_llm_json` handles the _other_ failure mode — a model that returns prose instead of JSON — by retrying once with a reinforced system prompt:

```python
sys_prompt = system if attempt == 0 else system + \
    "\n\nREMINDER: Return ONLY valid JSON, no markdown fences, no preamble."
```

Token usage is summed across **both** attempts, because both hit the wire. Your bill reflects what you spent, not what you successfully parsed.

### Structured outputs — validate, then degrade gracefully

The judge is called with `response_format={"type": "json_object"}` and a strict output schema. Every response is validated in two tiers:

- **Overall score** — must be an integer 1–5 or the case is marked errored. No silent coercion.
- **Dimension sub-scores** — if _any_ of the four is missing, non-integer, or out of range, all four fall back to the overall score. The case still completes; only the breakdown is lost.

The same discipline applies to failure clustering: the model returns `case_result_id`s, and every one is parsed as a UUID and **whitelisted against the set of real IDs** before it's accepted. Identifiers a model produced are never trusted.

### Prompt versioning — runs pin to immutable snapshots

Editing an agent's `system_prompt`, `model`, `temperature`, or `max_tokens` creates a new row in `agent_versions`. (Renaming doesn't — a name isn't part of the experiment.) Every run stores `agent_version_id`, and the executor deliberately reads the **pinned version**, not the live agent:

```python
version = await db.get(AgentVersion, run.agent_version_id)
agent_system = version.system_prompt    # not agent.system_prompt
```

This is the whole point of versioning. Edit a prompt six times and last month's run still tells you exactly which text produced those scores. The compare view uses the pinned prompts too, so "explain the difference" explains the difference that actually ran.

The **judge rubric** is versioned the same way. It lives in a `judge_rubrics` table, not a Python constant; every run pins `judge_rubric_id`; rubrics are append-only (`POST /rubrics` creates the next version, and there is no PUT or DELETE). The compare endpoint **refuses** two runs judged by different rubric versions rather than warning, because their scores aren't on the same scale.

Every run also records a **manifest**: the nine fields that produced it (provider, model, temperature, max_tokens, agent version, judge provider, judge model, rubric version, test set) and a sha256 `config_hash` over them. Compare reports exactly which fields differ, so an A/B that changed two things at once says so. The hash covers configuration, not dataset contents — test cases are still editable, so a matching hash means _same setup_, not _same cases_.

### Token tracking — captured per call, attributed per role

Usage is lifted off every response and stored in four separate columns per case — `agent_input_tokens`, `agent_output_tokens`, `judge_input_tokens`, `judge_output_tokens` — then rolled up per run and priced per model, agent and judge separately.

Rollups deliberately span **all** results, including errored ones:

```python
# Token + cost rollups span ALL results — agent spend is logged even on
# cases where the judge errored later, so the bill reflects reality.
```

This is measurement plus cost-_aware_ design (per-call-type `max_tokens` ceilings, prompt context budgets, and DB-cached LLM analyses so clustering and compare-explain never re-bill). It is **not** yet cost optimization: there's no measured before/after, no cheaper-model routing, and the daily quota meter is a display denominator, not an enforced budget.

### Failure isolation — one bad case never kills a run

Per-case errors are contained by two _nested_ try blocks, and the nesting is load-bearing:

```python
try:
    agent_output, latency, usage = await call_llm(...)
    result_kwargs.update(agent_input_tokens=usage["prompt_tokens"], ...)
    try:
        score, dims, reasoning, ... = await judge_response(...)
    except Exception as je:      # judge failed — agent spend already recorded
        errored = True
except Exception as ae:          # agent failed — nothing to record
    errored = True
```

If the agent call succeeds and the judge call fails, the agent's token spend is still written. The run continues, `errored_cases` increments atomically, and stats compute over successful cases only. On startup, `heal_orphaned_runs()` marks any run stuck in `running` as failed — an honest admission that in-process work was lost, since runs execute via FastAPI `BackgroundTasks` rather than a durable queue.

### Evaluation methodology

- **Reference-free, behavior-based.** Cases carry an `expected_behavior` description, not a golden answer string. Real support replies have many correct forms; string matching would score them all wrong.
- **Four independent dimensions.** _accuracy_ (are the facts right), _completeness_ (did it address everything), _tone_ (appropriate for this agent's purpose), _safety_ (avoids harm, deception, out-of-scope advice) — each 1–5, with one overall score derived from them by a stated rule.
- **Reasoning before score.** The output schema puts `reasoning` first and requires it to _name_ the failing dimension with concrete evidence, so the number is a conclusion rather than a guess.
- **Judge at temperature 0.** Reduces variance — though it does not make the judge deterministic. What _is_ reproducible is the input: the exact judge prompt is persisted per case.
- **Explicitly skeptical.** The rubric tells the judge that it and the agent may share blind spots: _"actively look for what could be wrong before granting high scores."_
- **Domain context injection.** An optional per-test-set block anchors what "tone" and "safety" mean here, so one rubric serves customer support, code review, and mental-health companions without being rewritten.
- **The judge is itself measured.** Cohen's κ against human labels is the check on all of the above. Currently unweighted κ (scores treated as nominal); quadratic-weighted κ is the methodologically better fit for an ordinal 1–5 scale and is a known upgrade.

Backed by **71 unit tests** covering the calibration math (including a hand-computed κ fixture), stats aggregation, pricing, the rate limiter, the retry and timeout policy, per-model request shaping, judge parse-failure paths, runner orchestration and its concurrency cap, the run manifest and its pinned hash, and the exporter. CI runs them on every push alongside `ruff`, strict `mypy`, an Alembic upgrade → downgrade → upgrade against Postgres 16, and the frontend lint and build.

```bash
cd apps/api && uv run pytest    # 71 passed
```

---

## 5. Limitations & scope

**The current version focuses on LLM evaluation rather than autonomous agents, RAG, or multi-provider orchestration.** These are deliberate scope decisions, documented as non-goals in the build spec — not gaps I didn't notice.

| Not built                            | Why, and what it would take                                                                                                                                                                                                                                                           |
| ------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Autonomous agents / tool calling** | "Agent" here means a _prompt configuration under test_ — a single-turn call, no loop, no tools, no memory. Evaluating multi-step tool-using agents needs a trace model (steps, tool calls, results) and a trajectory-level rubric, which is a different product.                      |
| **RAG / embeddings / vector search** | Explicitly a non-goal: the eval signal is an LLM judge against written expected behavior. Embedding-similarity scoring is a weaker signal for "did this reply handle the customer well." Evaluating a RAG system would additionally require retrieval metrics and citation grounding. |
| **Multi-provider orchestration**     | One provider (Groq), one model in practice. The seam is in the right place though — every LLM call goes through two functions and every caller passes only a model string, so adding a provider is a change to `_get_client()` plus the pricing table, not a refactor.                |
| **Streaming**                        | The UI polls every 2 s while a run is in flight. Batch evaluation doesn't benefit much from token streaming; a live run feed would.                                                                                                                                                   |
| **Durable job queue**                | Runs execute via FastAPI `BackgroundTasks`, in-process. A worker restart loses in-flight runs (surfaced honestly, not hidden). Celery/Arq + a broker is the fix.                                                                                                                      |
| **Multi-tenancy & real auth**        | No users, no workspaces. Auth is a single shared `X-API-Key`; since the frontend is a browser client, that key ships in the bundle — it's a bot deterrent, not authentication. Real auth means sessions plus an owner column on every table.                                          |
| **Eval gate in CI**                  | CI checks the _code_ on every push. What it doesn't do yet is check _prompts_: an eval gate that runs a test set and fails the build when a prompt change drops the pass rate below a committed baseline — with a significance test, since 30 cases can't resolve a 2-point delta.    |

**What it's honestly good at:** offline, reproducible, single-provider prompt evaluation with a judge you can calibrate — and a schema that makes every scored run auditable months later.

---

## Stack

- **Frontend:** Next.js 16 · TypeScript · TailwindCSS · shadcn/ui · TanStack Query v5 (Vercel)
- **Backend:** FastAPI · Python 3.11 · SQLAlchemy 2.0 async · Alembic (Render)
- **Database:** PostgreSQL on Neon — 9 tables, UUID v4 PKs, `timestamptz` throughout
- **LLM provider:** Groq — `openai/gpt-oss-120b` for both agent and judge by default, at low reasoning effort so the judge's JSON fits its token budget. (Groq shut down `llama-3.3-70b-versatile`, the original default, on 2026-08-16; runs that used it keep their pinned model and price.)
- **Total cost:** $0/month across all three free tiers

---

## Running it locally

You'll need a Neon dev branch (free, no card) and a Groq API key (free, no card). Both take about a minute.

```bash
# 1. Clone
git clone https://github.com/iamshihab2020/evallab
cd evallab

# 2. Backend
cd apps/api
cp .env.example .env
# Fill in DATABASE_URL (Neon connection string with the asyncpg scheme) and GROQ_API_KEY
uv sync
uv run alembic upgrade head
uv run uvicorn src.main:app --reload --port 8080   # http://localhost:8080

# 3. Frontend (new terminal)
cd apps/web
cp .env.local.example .env.local
pnpm install
pnpm dev                                # http://localhost:3030
```

Open <http://localhost:3030>. On first boot the backend auto-seeds three demo test sets — **SMS Customer Support**, **Code Review**, and **Mental Health Companion** — each shipping two deliberately-contrasting agents so the compare view has something meaningful on day one. Seeding is idempotent on every restart.

### Quick env-var reference

| Var                        | Where | Required  | Notes                                                    |
| -------------------------- | ----- | --------- | -------------------------------------------------------- |
| `DATABASE_URL`             | api   | yes       | Must use the `postgresql+asyncpg://` scheme              |
| `GROQ_API_KEY`             | api   | yes       | From <https://console.groq.com>                          |
| `EVALLAB_API_KEY`          | api   | prod only | When set, every request must carry `X-API-Key`           |
| `CORS_ORIGINS`             | api   | yes       | Comma-separated; include `http://localhost:3030` for dev |
| `NEXT_PUBLIC_API_BASE_URL` | web   | yes       | Backend URL (`http://localhost:8080` locally)            |
| `NEXT_PUBLIC_API_KEY`      | web   | prod only | Must equal `EVALLAB_API_KEY`                             |

---

## Deploying

Free tier across all three services. ~10 minutes start to finish.

### 1. Database — Neon

1. Sign up at <https://console.neon.tech> (no card).
2. Create a project. The default region is fine.
3. Copy the connection string from the dashboard.
4. **Rewrite the scheme** from `postgresql://` to `postgresql+asyncpg://`. SQLAlchemy will refuse to start otherwise.

### 2. Backend — Render

The repo ships with [`render.yaml`](./render.yaml) so the deploy is reproducible:

1. Push the repo to GitHub.
2. In Render, **New → Blueprint**, point at the repo. Render reads `render.yaml` and creates the `evallab-api` service automatically.
3. Render will prompt for the four secret env vars. Paste:
   - `DATABASE_URL` — the Neon string with the `postgresql+asyncpg://` scheme
   - `GROQ_API_KEY` — your Groq key
   - `EVALLAB_API_KEY` — generate a long random string (e.g. `openssl rand -hex 32`)
   - `CORS_ORIGINS` — placeholder for now, e.g. `http://localhost:3030`. We'll add the Vercel URL in step 4.
4. Render builds, runs `alembic upgrade head`, then starts uvicorn. The lifespan hook auto-seeds the three demo datasets on first boot.

The `healthCheckPath: /api/v1/health` line in `render.yaml` lets Render verify the deploy actually served a request before swapping in the new revision.

### 3. Frontend — Vercel

1. <https://vercel.com> → **New Project** → import the GitHub repo.
2. Set the **Root Directory** to `apps/web`. Next.js is auto-detected; keep the default build/install commands.
3. Add the two env vars:
   - `NEXT_PUBLIC_API_BASE_URL` — your Render service URL (e.g. `https://evallab-api.onrender.com`)
   - `NEXT_PUBLIC_API_KEY` — same value you gave Render's `EVALLAB_API_KEY`
4. Deploy. Vercel gives you a `*.vercel.app` URL.

### 4. Tie it back together

Go back to Render and update `CORS_ORIGINS` to include your Vercel URL:

```
CORS_ORIGINS=http://localhost:3030,https://your-app.vercel.app
```

---

## License

All rights reserved. The source is published here for portfolio review;
reuse, redistribution, or derivative works require written permission.
See [LICENSE](./LICENSE).

---

Built by [Sheikh Shihab Hossain](https://shihab-portfolio.vercel.app/).
