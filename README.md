# HumanScriptAI

HumanScriptAI is an AI-assisted platform for developing academic research and conference papers. It is built around three rules:
**evidence traceability**, **author control**, and **local-first AI (Ollama)**, which keeps API costs near zero.

It helps researchers go from a topic to a formatted manuscript:

For a complete service inventory and step-by-step rewrite, Humanizer, new-paper and
assessment workflows, see the [HumanScriptAI User Guide](docs/USER_GUIDE.md).
For the differences between Rewrite My Paper and the project Humanizer, the editing stages, scores and remaining acceptance gaps, see [How the HumanScriptAI Humanizer works](docs/humanizer_engine.md).

1. **Create a project**: title, domain, venue, paper type, citation style, objectives and authors.
2. **Research discovery**: searches Crossref, OpenAlex, Semantic Scholar, arXiv and PubMed, and extracts uploaded PDFs.
   It produces a literature matrix and *hypothesised* research gaps for the author to validate.
3. **Outline**: 16 standard sections that you can add, remove, reorder and edit.
4. **Section writing**: generate, regenerate, expand, summarize, improve clarity, refine, technical review and citation
   suggestions. Text streams over SSE, and output is a *proposal* that the author accepts or rejects.
5. **Writing-quality engine**: deterministic metrics with explicit criteria (sentence variation, openings, transitions,
   redundancy, terminology, unsupported claims and voice consistency).
6. **References**: IEEE/APA formatting, BibTeX, DOI verification, deduplication, citation-to-source mapping and an evidence map.
7. **Quality assurance**: eight parallel reviewer agents. Scores are computed from explicit criteria, not from LLM confidence.
8. **Export**: DOCX, PDF, LaTeX (IEEE/ACM/Springer/Elsevier/APA templates), BibTeX and Markdown.

The platform also provides an AI contribution log, collaborative editing with roles, comments, version history and restore,
and an author voice engine that learns from consented sample papers.

> **Integrity policy.** HumanScriptAI never fabricates references, results or statistics, and it does not implement
> AI-detector evasion, synonym spinning or injected errors. "Human-quality" means clear, well-argued, evidence-backed
> writing in the author's own voice. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#4-integrity-policy-enforced-in-code).

## Stack

| Layer | Technology |
|---|---|
| Frontend | Next.js 15, React, TypeScript, Tailwind, shadcn-style UI, TipTap, Zustand, TanStack Query, React Hook Form + Zod |
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic, SSE |
| AI | LangGraph multi-agent workflows; LLM router: **Ollama** (default), OpenAI, Anthropic, Gemini, OpenAI-compatible |
| Data | PostgreSQL 16 + pgvector, Redis, Celery, MinIO (S3) |
| Ops | Docker Compose, NGINX, Prometheus metrics, structlog JSON logs |

## Cost model: Ollama first

All generation and embeddings run on local Ollama models by default, so the cost is **$0 per call**:

| Tier | Model | Used for |
|---|---|---|
| light | `qwen2.5:3b` | query planning, short JSON |
| standard | `qwen2.5:7b` | source analysis, claim checks, reviews, refine |
| heavy | `gemma3:12b` | section drafting, outline |
| embeddings | `nomic-embed-text` | semantic retrieval |

Paid APIs are **opt-in**. A paid provider is used only when its key is set, the project enables
"allow paid models", and the plan permits it. Even then it serves only as a fallback, unless you set
`LLM_ROUTING_POLICY=quality_first`. To guarantee that no paid calls are made, set `LLM_ROUTING_POLICY=local_only`.
Every call's tokens and cost are logged and shown on the usage and transparency pages.

## Quick start (Docker)

```bash
cp .env.example .env                     # set JWT_SECRET, POSTGRES_PASSWORD, S3 keys
docker compose up -d --build             # postgres, redis, minio, api, worker, web, nginx

# Ollama — either reuse an existing container on this host…
scripts/connect-ollama.sh ollama         # attaches it to the compose network as "ollama"
# …or run the bundled one
docker compose --profile ollama up -d ollama

scripts/pull-models.sh                   # pulls the 4 default models
open http://localhost:8580               # app;  API docs: http://localhost:8580/api/docs
```

Seed default users:

```bash
cd backend
.venv/bin/python scripts/seed_users.py
# admin: admin@humanscriptai.local / AdminPass123!
# test:  test@humanscriptai.local  / TestPass123!
```

### One-command start + validation

```bash
scripts/start-and-test.sh
```

This script starts the Docker stack, waits for readiness, runs smoke checks, backend tests/lint, and frontend lint/build.
It also runs frontend unit tests when your local Node version is 20+.

Useful modes:

```bash
scripts/start-and-test.sh start    # start app only
scripts/start-and-test.sh tunnel   # start app + Cloudflare public tunnel
scripts/stop.sh                    # stop app containers
scripts/stop.sh clean              # stop + remove volumes (resets data)
```

Database migrations run automatically when the `api` container starts (`alembic upgrade head`).

### Local development

```bash
(cd backend && uv sync)                  # creates backend/.venv incl. dev tools
scripts/dev.sh                           # infra in Docker; API on :8010 with in-process jobs
cd frontend && npm install && NEXT_PUBLIC_API_URL=http://localhost:8010/api/v1 npm run dev
```

## Configuration

Start with the [step-by-step API key and production setup guide](docs/API_KEYS.md). See `.env.example` (Compose) and `backend/app/core/config.py` (all settings). Key variables:

| Variable | Default | Purpose |
|---|---|---|
| `LLM_ROUTING_POLICY` | `local_first` | `local_only` / `local_first` / `quality_first` |
| `OLLAMA_BASE_URL` | `http://ollama:11434` | Ollama endpoint |
| `OLLAMA_MODEL_LIGHT/STANDARD/HEAVY` | see above | per-tier local models |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `COMPAT_*` | empty | optional paid/compatible fallback |
| `GROQ_LLM_API_KEY`, `GROQ_LLM_BASE_URL`, `GROQ_LLM_MODEL` | empty / Groq defaults | optional Groq validation and fallback provider |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI` | empty | enable Google sign-in |
| `FREE_TRIAL_DAYS`, `FREE_TRIAL_MONTHLY_QUOTA` | `14`, `5000000` | free trial window and quota for new/free users |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` | empty | enable Razorpay checkout/order verification |
| `APP_BASE_URL` | `http://localhost:8580` | browser redirect base for OAuth callbacks |
| `CONTACT_EMAIL` | — | polite-pool identification for Crossref/OpenAlex |
| `OPENALEX_API_KEY` | empty | authenticated OpenAlex literature search and DOI fallback |
| `SEMANTIC_SCHOLAR_API_KEY` | empty | higher Semantic Scholar rate limits |

Keep secrets on the server. Public identifiers such as the Razorpay checkout key ID and Google OAuth client ID are not secrets.

## Testing

```bash
cd backend
.venv/bin/python -m pytest tests -q      # 51 tests: unit + API integration + agent workflows + security
.venv/bin/ruff check app tests evals
cd ../frontend
npm run lint && npm test && npm run build
npx playwright test                      # E2E (needs the stack running; set E2E_BASE_URL)
cd ../backend && uv sync --group load    # load test (Locust) against the running stack
.venv/bin/locust -f tests/load/locustfile.py --host http://localhost:8580 -u 50 -r 5 -t 2m --headless
```

The backend tests need the compose Postgres (with a `humanscriptai_test` database) and Redis. LLM and academic APIs
are replaced with deterministic fakes and HTTP mocks.

## Independent document assessments

The existing new-paper, rewrite, Humanizer and multi-model editing workflows are unchanged.
Open **Assess Document** in the sidebar, **Assessments** inside a project, **Assess Document**
in a saved editor section, or **Assess output** on a completed rewrite.

1. Paste text, upload PDF/DOCX/TXT, select an existing project source, or choose a saved
   section version/manuscript. Review the extracted preview and exclude unsuitable prose.
2. Run **AI Writing Indicators**, **Academic Quality**, or both. Each gets its own job,
   status and immutable report. Re-running creates a new report, not a document edit.
3. Navigate findings to the snapshot, review citation/submission tabs, and download
   separate PDF, DOCX or JSON reports. History retains the content hash and version.
   Deleting an assessment input deletes its reports/feedback, not the original paper.

**AI Writing Indicators is experimental, not an authorship classifier.** It measures
sentence variation, lexical diversity and repetition locally. There is no validated
AI probability, detector-pass guarantee, or equivalence to GPTZero/Turnitin.
The release contains no trained transformer detector or representative detector dataset.

**Academic Quality uses documented deterministic checks.** Seven dimensions are shown,
but unsupported judgments are explicitly **Not assessed**. Current checks cover surface
clarity, specified heading presence, known terminology variants, structured reference
consistency and a supplied word limit. Scientific validity, methodology, grammar,
full-text claim support and venue formatting still need expert/existing project review.
An overall checklist score requires at least four assessable dimensions; it never
incorporates the writing indicator. Prior citation metadata is labelled as prior
verification, not a new claim-support check.

Assessments use the existing private PostgreSQL/Celery deployment, with no new
paper-processing providers or runtime dependencies. Migration **0004** adds assessment
tables; Compose applies it on API startup. Configure `ASSESSMENT_MAX_WORDS` (15,000)
and `ASSESSMENT_DAILY_JOBS` (40 independent jobs per user per rolling 24 hours).
For production, configure TLS and disk/backup encryption at the infrastructure layer.

See [architecture and enhancement plan](docs/ai_assessment_enhancement_plan.md),
[rubric and limitations](docs/ASSESSMENTS.md), and
[offline ML data governance/pipeline](backend/ml/DATA_CARD.md).

## Existing writing and citation evaluation suites

These measure **correctness, not fluency** (`backend/evals/`):

```bash
cd backend
.venv/bin/python -m evals.run_evals --suite writing       # offline: quality engine ranks better text higher
.venv/bin/python -m evals.run_evals --suite references    # live Crossref/OpenAlex: real vs corrupted/fabricated refs
.venv/bin/python -m evals.run_evals --suite grounding     # LLM claim-support judge (accuracy + over-claim safety)
DATABASE_URL=postgresql+asyncpg://hsai:hsai@localhost:55450/humanscriptai_test \
  .venv/bin/python -m evals.run_evals --suite consistency # real writing pipeline: no invented citations/numbers/experiments
```

Results are written to `evals/results/*.json`. Use `--min-accuracy 0.9` to gate CI.

Latest local run (Ollama, no paid APIs):

| Suite | Result |
|---|---|
| writing | 8/8 |
| references | 12/12. All fabricated, corrupted and mismatched references are detected |
| grounding (`qwen2.5:7b`) | 5/8 exact labels, **0 over-claims**. Errors only confuse unsupported and contradicted, or are stricter than needed |
| consistency (`gemma3:12b`) | 3/3. No invalid citations, invented numbers or unsupported experiment claims |

## Operations

- `scripts/backup.sh` / `scripts/restore.sh`: pg_dump plus object-storage mirror. You can also use `docker compose --profile backup`.
- `GET /health`, `/health/ready` (DB, Redis and storage) and `/metrics` (Prometheus: latency, LLM calls, tokens, cost, failures, tasks).
- Celery queues: `ai` (LangGraph workflows), `io` (PDF extraction, exports) and `default`, with task priorities and retries.

## Project layout

UI branding uses the shared `frontend/src/components/common/logo.tsx` component:
a transparent SVG mark plus a theme-aware wordmark, with a mark-only compact variant.
The same SVG supplies the browser icon. Keep the full promotional PNG out of navigation
headers; its whitespace and tagline are unsuitable at small sizes.

```
backend/   app/{api,agents,core,models,schemas,services,workers}, alembic/, tests/, evals/
frontend/  Next.js app (src/app, components, lib, stores), vitest + Playwright tests
nginx/     reverse proxy (SSE-friendly, security headers, upload limits)
scripts/   connect-ollama, pull-models, dev, backup, restore
docs/      ARCHITECTURE.md (architecture, API contracts, DB schema, agent graphs, security, performance)
```

## Development phases

| Phase | Status |
|---|---|
| 1. Foundation: auth, DB, dashboard, projects | ✅ |
| 2. Research intelligence: academic search, PDF processing, literature matrix, outline | ✅ |
| 3. AI writing engine: LangGraph agents, streaming section generation, voice engine, editor | ✅ |
| 4. Verification: citations, evidence map, technical, methodology and statistical review, quality scores | ✅ |
| 5. Publishing: IEEE/ACM/Springer/Elsevier/APA templates; DOCX/PDF/LaTeX/BibTeX/Markdown | ✅ |
| 6. Production SaaS: plans and usage limits, metrics, Docker deployment, backups | ✅ including admin-configurable USD pricing, free trial onboarding and Razorpay billing |
