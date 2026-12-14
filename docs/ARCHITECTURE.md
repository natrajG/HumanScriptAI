# HumanScriptAI — Technical Architecture

## 1. System overview

```
Browser ──► NGINX (:8580) ──┬──► web   (Next.js 15, :3000)
                            └──► api   (FastAPI, :8000)  /api/v1/*, SSE streaming
                                   │
          ┌────────────────────────┼──────────────────────────────┐
          ▼                        ▼                              ▼
   PostgreSQL 16 + pgvector     Redis 7                    MinIO (S3, private bucket)
   (data, embeddings, FTS)  (cache, rate limits,           (uploads, exports)
                             Celery broker, locks)
                                   ▲
                                   │
                worker (Celery: queues ai | io | default, priorities 0-9)
                   │   LangGraph workflows, PDF extraction, exports
                   ▼
        LLM router ──► Ollama (local, default, $0)  ──► optional paid fallback:
                                                       OpenAI · Anthropic · Gemini · OpenAI-compatible
        Academic APIs: Crossref · OpenAlex · Semantic Scholar · arXiv · PubMed
```

Backend layering (clean architecture):

| Layer | Path | Responsibility |
|---|---|---|
| API | `app/api/v1/*` | HTTP contracts, validation (Pydantic v2), authorization |
| Agents | `app/agents/*` | LangGraph workflows, prompts, evidence packs |
| Services | `app/services/*` | LLM router, academic search, citations, quality engine, exports, storage, jobs |
| Models | `app/models/entities.py` | SQLAlchemy 2 ORM (async, asyncpg) |
| Core | `app/core/*` | config, DB pools, security (JWT/Argon2), deps (RBAC, rate limits), logging, metrics |
| Workers | `app/workers/celery_app.py` | Celery tasks with retries, acks_late, idempotency |

## 2. Cost model: Ollama-first LLM routing

`app/services/llm/router.py` chooses a provider per request from a **tier** (`light` / `standard` / `heavy`),
which the calling agent sets according to task complexity:

| Tier | Default local model | Typical tasks |
|---|---|---|
| light | `qwen2.5:3b` | query planning, classification, short JSON |
| standard | `qwen2.5:7b` | source analysis, claim-support checks, summarize/clarity/refine, reviews |
| heavy | `gemma3:12b` | section drafting, outline, research planning |
| embeddings | `nomic-embed-text` (768-d) | pgvector retrieval |

Routing policies (`LLM_ROUTING_POLICY`):

- `local_only`: Ollama only. Paid APIs are never called.
- `local_first` (default): Ollama first. A paid provider is tried only if Ollama fails **and** the project has
  `allow_paid_models=true` **and** the user's plan allows it.
- `quality_first`: paid models first for `heavy` tasks (opt-in), with Ollama as the fallback.

Every call is recorded in `ai_generation_logs` with its provider, model, tokens, latency and cost. Local calls cost $0.
Paid pricing comes from `MODEL_PRICING`. `/api/v1/usage` and the transparency page report the share of local versus paid calls.
API keys stay on the server. The frontend only sees provider names and their status (`/api/v1/llm/providers`).

## 3. LangGraph agent workflows

All agents share `Deps` (DB session, project, user, run). The `@isolated` decorator gives each concurrent node its own DB session.
Progress is appended to `agent_runs.progress` (JSONB) and the UI polls it.

**Discovery** (Agents 1 + 2, `agents/discovery.py`):
`plan_queries → search (5 APIs, concurrent) → store (dedupe by DOI/title) → embed_and_rank → analyze_sources → synthesize`
The output is a literature matrix (themes, methods, findings, limitations) plus research gaps. **Gaps are labelled
as hypotheses** and the author validates them (`PATCH /projects/{id}/gaps/{i}`).

**Outline** (Agent 1, `agents/outline.py`): `plan_research → build_outline → persist`. It starts from the 16
standard sections. Authors can add, remove, reorder and edit sections.

**Section writing** (Agents 3, 4 and 7, `agents/writing.py`). This is a streaming pipeline, not a graph:
1. `prepare_write` builds an **evidence pack**: pgvector retrieval over source chunks and abstracts, labelled `[S1]..[Sn]`.
   For technical sections it also gets a brief from the Technical Specialist. Results come only from author notes, otherwise
   `[AUTHOR INPUT NEEDED: …]` placeholders are inserted.
2. Ollama streams the draft to the browser over SSE.
3. `finalize_write` maps the `[S#]` labels to real references (`[@citekey]`). Unknown labels are reported as
   `invalid_citation_labels` and are never turned into references. It then scores the text with the quality engine.
4. The result is a **proposal**. It reaches the manuscript only when the author accepts it. Accepting creates a
   `section_versions` row linked to the AI log entry (`origin = ai_drafted | ai_edited`).

Writing actions: generate, regenerate, expand, summarize, improve_clarity, refine (Academic Refiner, which
shows a diff with before/after metrics), technical review and citation suggestions.

**Quality review** (Agents 5–9 + 8, `agents/review.py`). Eight reviewer nodes run in parallel and fan in to `aggregate`:
`writing | methodology | statistics | technical | logic | citations | completeness | formatting → aggregate`.
Deterministic metrics come first. LLM reviewers add issues, but each **score is computed from explicit criteria**
(issue counts and severities, verified-reference ratio, claim support, placeholders), not from model confidence.

## 4. Integrity policy (enforced in code)

- References enter the system only from academic APIs, DOI lookup or user input, and every reference keeps its
  source mapping. Verification (`verify_reference`) reports `verified | mismatch | suspicious | not_found` and **never silently corrects** data.
- Generation can only cite evidence-pack labels. Uncited strong claims are flagged as `evidence_support` issues.
- No experimental numbers are invented. Prompts forbid it, and the consistency eval checks it.
- Detector evasion, synonym spinning and injected errors are not implemented. The refiner improves clarity and voice only.
- Style references require explicit consent (`style_consent`). Documents are never used for training unless
  `training_consent=true`.

## 5. API contracts (REST, `/api/v1`)

Full OpenAPI: `GET /api/docs` (non-production). Summary:

| Area | Endpoints |
|---|---|
| Auth | `POST auth/register, auth/login, auth/refresh` (rotation with reuse detection), `auth/logout`; `GET/PATCH auth/me` |
| Projects | `GET/POST projects`; `GET/PATCH/DELETE projects/{id}`; `GET projects/{id}/role`; authors CRUD |
| Sections | `GET/POST projects/{id}/sections`; `POST …/sections/reorder`; `GET/PATCH/DELETE sections/{id}` (optimistic `version`, 409 on conflict); versions list/get/restore |
| Comments | `GET/POST projects/{id}/comments`; `PATCH/DELETE comments/{id}` |
| Research | `POST projects/{id}/search`; sources CRUD; `GET sources/{id}/passages`; documents upload/list/delete/reprocess |
| Workflows | `POST projects/{id}/runs` `{workflow: discovery\|outline\|review\|verify_references, params, priority, idempotency_key}`; `GET runs/{id}`; `GET projects/{id}/literature`; `PATCH projects/{id}/gaps/{i}` |
| AI writing | `POST sections/{id}/ai/stream` (SSE: `delta`, `proposal`, `error`, `done`); `ai/write`; `ai/technical-review`; `ai/citation-suggestions`; `sections/{id}/review`; `POST quality/analyze`; `POST ai/refine` |
| Transparency | `GET projects/{id}/ai-logs`; `POST ai-logs/{id}/decision` (accept/reject/edit); `GET projects/{id}/transparency` |
| References | `GET/POST projects/{id}/references`; `…/from-doi`; `POST sources/{id}/reference`; `PATCH/DELETE references/{id}`; `POST references/{id}/verify`; `POST …/references/dedupe`; `GET …/references.bib` |
| Evidence | `GET projects/{id}/evidence`; `PATCH evidence/{id}` |
| Reviews | `GET projects/{id}/reviews`; `GET reviews/{id}` |
| Export | `GET templates`; `POST/GET projects/{id}/exports` `{format: docx\|pdf\|latex\|bibtex\|markdown, template}`; `GET exports/{id}/download`; `GET projects/{id}/preview` |
| Ops | `GET usage, dashboard, llm/providers, admin/stats`; `GET /health, /health/ready, /metrics` (Prometheus) |

Errors use the format `{"detail": "..."}`. Status codes: 401 unauthenticated, 403 role too low, 404 no project access (no
existence leak), 409 conflicts, 413/415 for invalid uploads, and 429 with `Retry-After`.

## 6. Database schema (PostgreSQL 16 + pgvector)

Every table uses UUID primary keys and `created_at`/`updated_at` timestamps, with foreign keys set to `ON DELETE CASCADE` (or `SET NULL` for authorship).
The migration lives in `backend/alembic/versions/`.

| Table | Purpose / key columns |
|---|---|
| users | email (unique), Argon2 hash, role, training_consent |
| refresh_tokens | token_hash, family_id (rotation/reuse detection), expires/revoked |
| subscriptions | plan (free/pro/team), monthly token and project limits |
| research_projects | brief, citation_style, template, voice_profile, literature_matrix, research_gaps, allow_paid_models |
| project_authors | user ↔ project role (owner/editor/reviewer/viewer), contribution |
| research_sources | provider metadata, DOI, abstract, analysis, themes, `embedding vector(768)` (HNSW) |
| source_documents | uploaded PDF/DOCX/TXT: sha256 (idempotent), storage key, extraction status, style-reference consent |
| source_chunks | page-aware text chunks with `embedding vector(768)` (HNSW) |
| research_sections | key, title, position, guidance, author_notes, content html/text, origin, version |
| section_versions | immutable snapshots, origin, ai_log_id, change summary |
| references | CSL-like metadata, cite_key, verification status/details, source_id |
| citations | section ↔ reference occurrences |
| evidence_claims | claim, reference, source passage, DOI/URL, support label, verification status |
| writing_reviews | scope, criterion scores, issues, criteria definitions |
| ai_generation_logs | agent, task, provider, model, tokens, cost, latency, contribution type, author_decision |
| agent_runs | kind, status, idempotency_key, progress (JSONB), result, error |
| project_comments | threaded comments anchored to sections, resolved flag |
| document_exports | format, template, status, storage key, warnings |
| audit_logs | actor, action, entity, IP, metadata |

Indexes cover foreign keys, `(project_id, position)`, `(project_id, doi)` (unique for sources), `(user_id, created_at)`
for AI logs, and HNSW (cosine) on embeddings. Unique constraints: `(project_id, cite_key)`, `(project_id, user_id)` for
authors, `(section_id, version)`, and `idempotency_key` on runs and exports. The `pg_trgm` extension is enabled for fuzzy title matching.

## 7. Security

- JWT access tokens (15 min) and opaque refresh tokens stored hashed. Refresh rotates the token, and reuse of an old token revokes the whole family.
- Argon2id password hashing and a password strength policy.
- RBAC: a global role (user/admin) plus a per-project role. Every project-scoped query passes through `project_access()`.
- Rate limits use a Redis sliding window: login per IP, API per user, AI per user and plan. Responses return 429 with `Retry-After`.
- Uploads are validated by size, extension and **magic bytes**. Files go to a private S3 bucket, and downloads stream through the API after authorization.
- AI-generated HTML is sanitized with an allow-list before storage. Security headers are set in the API and NGINX.
- Audit logs cover auth, sharing, exports and deletions. `scripts/backup.sh` and `scripts/restore.sh` (pg_dump plus bucket mirror) handle backups.

## 8. Performance and reliability

- Async I/O end to end (FastAPI, asyncpg pool, httpx). Long work runs on Celery (`ai` and `io` queues, with priorities) and never blocks requests.
- Runs are idempotent (`idempotency_key`), and document processing is idempotent by sha256. Tasks use `acks_late` and retry with backoff on connection errors.
- Redis caches academic search responses and DOI lookups. Embeddings are generated in batches.
- Prometheus `/metrics` covers request latency, LLM calls, tokens, cost, failures and task outcomes. Logs are structured JSON (structlog).
