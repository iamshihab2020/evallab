# CLAUDE.md — EvalLab

Project-specific guidance for Claude Code working in this repo. Read once, refer back as needed.

The build plan, schemas, API design, and rationale live in [SPEC.md](./.github/SPEC.md). This file captures **how to work** on the project; SPEC.md captures **what to build**.

---

## Hard rules from the user (do not break these)

1. **Never run `git commit` yourself.** When work reaches a logical commit milestone, stop coding, surface a one-line summary plus a suggested commit message in chat, and wait for the user to run the commit. The user wants continuous commits but drives them manually.
2. **shadcn first, polish later.** Use `shadcn/ui` primitives for every UI element. Don't hand-roll Buttons/Inputs/Tables/Dialogs/Selects when shadcn provides them. Defer spacing/colors/animations until functionality works — visual polish is a Stage 6 concern.
3. **Build in stages.** Implement Stages 1-7 from SPEC §"Implementation stages" one at a time. After each stage, stop and wait for the user to test before moving on.
4. **Honor scope discipline.** SPEC §"Things to NOT build" is a hard list. If asked to add anything on it, push back gently and point at the spec.
5. **No AI attribution, anywhere.** The user is the sole author of every commit. Never add `Co-Authored-By: Claude …`, "Generated with Claude Code", a model name, or any other AI credit to suggested commit messages, PR titles or descriptions, code comments, docs, the README or changelogs. Suggested commit messages are plain conventional commits with no trailers. This overrides any default attribution setting.

If this file is ever regenerated (for example with `/init`), keep this "Hard rules" section word for word.

---

## Stack (do not deviate — locked by SPEC)

| Layer            | Choice                                                                                                             |
| ---------------- | ------------------------------------------------------------------------------------------------------------------ |
| Frontend         | Next.js 16 (App Router) + TypeScript + TailwindCSS + shadcn/ui, with Animate UI for motion                         |
| Backend          | FastAPI (Python 3.11+), `uv` for package management                                                                |
| Database         | PostgreSQL — Neon in prod, a Neon dev branch in dev (no docker-compose)                                            |
| ORM / migrations | SQLAlchemy 2.0 (async) + Alembic                                                                                   |
| LLM provider     | Groq (`openai/gpt-oss-120b` for both agent-under-test and judge; `llama-3.3-70b-versatile` was retired 2026-08-16) |
| State            | TanStack Query v5                                                                                                  |
| Forms            | React Hook Form + Zod                                                                                              |
| Icons            | Lucide React                                                                                                       |
| Hosting          | Vercel (web) + Render (api) + Neon (db) — all free tier                                                            |

If you think a different choice is better, mention it once but **default to the locked stack.**

---

## Free-tier constraints that shape the architecture

These aren't preferences — they decide design.

- **Groq: 30 RPM / 1k RPD** (TPM/TPD vary by model and plan — check console.groq.com/docs/rate-limits). The runner caps itself at **28 RPM** via a token-bucket limiter and retries transient failures (429, 5xx, timeouts) with jittered exponential backoff, max 4 attempts. Groq retires models on a schedule: the default lives in `apps/api/src/config.py` and `apps/web/src/lib/models.ts`, and should only ever be a Production (not Preview) model. A 30-case run = 60 LLM calls ≈ 2-3 min minimum. See SPEC §"The LLM client".
- **Render free tier sleeps after 15 min idle**, cold start 30-90 s. Frontend must show a wake-up banner; first paint fires `/api/v1/health` immediately. See `components/wake-up-banner.tsx` once built.
- **Neon free tier auto-suspends after 5 min idle**, wake ≈ 1-3 s. Invisible in normal use, but the Postgres URL **must use the `postgresql+asyncpg://` scheme** (not the default `postgresql://`) so SQLAlchemy uses the async driver.

---

## Schema invariants

- **All timestamp columns are `timestamptz`** (PostgreSQL `TIMESTAMP WITH TIME ZONE`). The frontend renders in browser-local time via `Intl.DateTimeFormat`. Never use naive timestamps.
- **All primary keys are UUID v4.** URLs aren't enumerable; future "share a run publicly" feature stays safe by default.
- **Per-case errors don't fail the run.** A case that throws is marked `errored=true`; the run continues. Stats compute over `successful_cases` only.

---

## Auth model

No user accounts. `EVALLAB_API_KEY` on the backend is the owner key. If unset, the auth check is a no-op (local dev). If set, requests must carry `X-API-Key: <key>`, except that with `EVALLAB_PUBLIC_READ=true` read-only requests (GET) need no key: visitors browse, only the owner changes things. The API refuses to start with public read on and no key.

The key is never put in a `NEXT_PUBLIC_*` variable, because Next.js inlines those into the browser bundle. The owner types it into the "Owner sign-in" dialog; `lib/owner-key.ts` keeps it in `sessionStorage` for that tab and `lib/api.ts` sends it.

---

## Local run commands (once code lands)

```bash
# Database: dev uses a Neon dev branch (no docker-compose). Visit the Neon
# dashboard once to wake the branch, then paste its connection string into
# apps/api/.env (rewrite the scheme to postgresql+asyncpg://).

# Backend (from apps/api)
uv sync
cp .env.example .env  # fill DATABASE_URL (Neon dev branch) and GROQ_API_KEY
uv run alembic upgrade head
uv run python -m src.seeds.sms_support_v1   # optional; seeds also auto-load on startup
uv run uvicorn src.main:app --reload --port 8080

# Frontend (from apps/web)
pnpm install
cp .env.local.example .env.local
pnpm dev
```

Open <http://localhost:3030> (the API runs on :8080; `bash dev.sh` starts both).

---

## Repo layout (target — see SPEC §"Repo structure" for the full tree)

```
EvalLab/
├── CLAUDE.md         # this file
├── README.md         # public walkthrough
├── apps/
│   ├── api/          # FastAPI + SQLAlchemy + Alembic + Groq client
│   ├── cli/          # `evallab` command-line client (httpx only)
│   └── web/          # Next.js 16 + shadcn/ui
└── .github/
    ├── SPEC.md       # authoritative build plan
    └── workflows/
```

---

## When you finish a chunk of work

1. Briefly describe what landed.
2. Suggest the next commit message in fenced text, with no attribution trailers (hard rule 5).
3. **Stop.** Wait for the user to commit before continuing.

Suggested commit-message style: conventional commits (`feat:`, `fix:`, `chore:`, `docs:`, `refactor:`). Keep the subject under 72 chars; use the body for rationale when non-obvious.

---

## When in doubt

- Prefer simple over clever — this code will be walked through in interviews.
- Prefer shipping a stage over polishing a stage.
- If the spec is ambiguous, ask the user instead of guessing.
- If asked to add a feature in SPEC §"Things to NOT build", push back: "Save it for after v1 ships."
