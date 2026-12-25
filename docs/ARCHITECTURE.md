# HumanScriptAI — Technical Architecture

Rewrite Paper uses the existing authenticated API, Celery AI queue, Redis job state and paid AI gateway. See the [editorial audit and deployment configuration](humanizer_engine_audit.md) and [benchmark evidence](humanizer_benchmark_report.md). The browser writing-pattern checker is not part of this pipeline.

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
`plan_queries → search (selected APIs or included project library) → store (dedupe by DOI/title) → embed_and_rank → analyze_sources → synthesize`

`SearchIn` and `DiscoveryInputs` share inclusive `year_from`/`year_to`, `providers` and `library_only`. The API resolves omitted online providers by domain before queueing. The worker revalidates inputs. External clients send date filters and check returned years locally; cache keys include both bounds. Library-only runs skip query generation and scholarly APIs, matching included title, abstract or DOI metadata within the project. Both paths restrict ranking, analysis and synthesis to the run's matched IDs. `agent_runs.result` records queries, provider counts/errors, undated exclusions and matched, newly analysed and synthesized IDs. Synthesis uses up to 20 analyses. The matrix retains its run ID and synthesis IDs; no usable analysis leaves the previous matrix intact. A total provider outage fails the run.

The output is a literature matrix (themes, methods, findings, limitations) plus research gaps. **Gaps are labelled
as hypotheses** and the author validates them (`PATCH /projects/{id}/gaps/{i}` with the displayed gap ID).

`services/academic/synthesis.py` maps model labels to the actual analysis IDs. Claims with missing or unknown labels are dropped; disagreements require two distinct sources. Matrix and planner reads exclude claims whose supporting records are no longer included. Gap decisions are matched by normalized hypothesis and exact supporting ID set under a project lock. Unmatched decisions remain in `literature_matrix.prior_decisions`, outside current synthesis and planning. The plan editor submits the project timestamp and explicit gap-to-question links with the edited question list. Only active accepted gaps with available support qualify. Thesis proposals record evidence IDs and check them again at approval.

**Outline** (Agent 1, `agents/outline.py`): `plan_research → build_outline → persist`. Paper projects retain
their flat outline and fill missing plan fields and guidance directly. Full theses instead store a proposal in
`agent_runs.result`. The planner uses saved objectives and questions, selected notes, confirmed requirements,
literature themes, gap hypotheses and excerpts from up to ten included source records. `services/outline_proposal.py`
distinguishes AI suggestions from optional starter sections. The editor-only apply endpoint locks the project,
run and sections, rejects stale or previously applied proposals, and records the selection in the same transaction.
It never replaces existing prose or citations. Front matter and appendices do not consume chapter numbers.

**Section writing** (Agents 3, 4 and 7, `agents/writing.py`). This is a streaming pipeline, not a graph:
1. `prepare_write` builds an **evidence pack**: pgvector retrieval over source chunks and abstracts, labelled `[S1]..[Sn]`.
   For technical sections it also gets a brief from the Technical Specialist. Results come only from author notes, otherwise
   `[AUTHOR INPUT NEEDED: …]` placeholders are inserted.
2. Ollama streams the draft to the browser over SSE.
3. `finalize_write` maps the `[S#]` labels to real references (`[@citekey]`). Unknown labels are reported as
   `invalid_citation_labels` and are never turned into references. It then scores the text with the quality engine.
4. The result is a **proposal**. It reaches the manuscript only when the author accepts it. Accepting creates a
   `section_versions` row linked to the AI log entry (`origin = ai_drafted | ai_edited`).

Writing actions: generate, regenerate, expand, summarize, improve_clarity, refine, technical review and citation suggestions.
Guided actions use the same proposal pipeline with individual word budgets: brainstorm, thesis_statement,
takeaways, structure_notes, paragraph, literature_review, introduction, conclusion and survey_questions
(requires `survey_relevant=true`). Selections provide context, not replacement ranges. On acceptance the editor
checks the original text and appends the proposal. A guided addition to author text is recorded as mixed
authorship with a drafted AI contribution. Humanizer presets reuse `/ai/refine`, its evidence checks and diff.

**Quality review** (Agents 5–9 + 8, `agents/review.py`). Eight reviewer nodes run in parallel and fan in to `aggregate`:
`writing | methodology | statistics | technical | logic | citations | completeness | formatting → aggregate`.
Deterministic metrics come first. LLM reviewers add issues, but each **score is computed from explicit criteria**
(issue counts and severities, verified-reference ratio, claim support, placeholders), not from model confidence.
AI checklists use selected excerpts (5,000 words; logic 4,500), not complete-document coverage.

**Coverage review** (`agents/coverage.py`): `POST projects/{id}/runs` with `workflow: "review"` and
`params: {"mode":"coverage"}` saves a `WritingReview` of kind `coverage` before dispatch. Its ordered manifest
records section IDs, titles, parents, versions and SHA-256 text hashes. Each delivery checks the manifest and
research-question hash, processes up to four model calls and checkpoints each result. Text windows are at most
9,000 characters; groups of up to six batches are reduced using verified quotations. Cross-section findings
must cite two distinct sections. This path assigns no scores. `GET projects/{id}/reviews?kind=coverage` returns
history metadata; `GET reviews/{id}` returns the detailed report with a fresh staleness comparison.
Optional `params.retry_id` forks an unchanged incomplete report, preserving successful batches and the old report.
For targeted runs, `params.focus` selects `scientific`, `argument`, `technical`, `structure`, `chapter`,
`readability`, `peer`, `language` or `custom`. Only `custom` accepts `instructions` (1–1,000 characters).
Retries inherit these inputs. Targeted findings include impact, uncertainty, severity and optional plain-text
replacement. `POST sections/{id}/reviews/{review_id}/findings/{index}/{accept|reject}?base_version=…`
uses the stored proposal, not client-supplied text. Editors only; locks the report and section and checks the
saved manifest before deciding. Acceptance requires a unique matching text run and uses the existing version,
AI log and citation update path. Rejection records the decision without modifying the section.

**Submission checklist** (`services/submission.py`): `GET projects/{id}/submission-checklist` reads the
ordered saved manuscript, latest coverage batches, export template, planning rules, references and current
citation-linked claims. It links up to ten successful project indicator jobs without running an assessment.
`POST projects/{id}/submission-checklist/judgment` requires reviewer access or higher, a nonblank note,
`reviewed` or `revise`, and the current revision. The revision covers the section manifest, project plan,
layout, rules, references, evidence and checklist issues. A mismatch returns 409. Each decision creates a
`scientific_judgment` review and audit event; previous decisions do not change manuscript text or gate export.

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
| Research graph | `GET projects/{id}/sources/{source_id}/similar` returns up to nine included neighbours by positive pgvector cosine similarity within the project. Uses stored source embeddings, not passage vectors or citation counts. Missing vectors yield no edges. Notebook creation revalidates the selected IDs. |
| Source notebook | `GET projects/{id}/notebook`; beneath it: `POST sets`, `GET/POST threads/{id}`, `POST notes/{message_id}`, `POST brief`, `GET pdf/{document_id}` |
| Workflows | `POST projects/{id}/runs` `{workflow: discovery\|outline\|review\|verify_references, params, priority, idempotency_key}`; `GET runs/{id}`; `GET projects/{id}/literature`; `PATCH projects/{id}/gaps/{i}` |
| Thesis approval | `POST projects/{id}/outline/{run_id}/apply` with `plan_fields`, `guidance_keys` and `additions` (offered section keys mapped to author-confirmed titles) |
| AI writing | `POST sections/{id}/ai/stream` (SSE: `delta`, `proposal`, `error`, `done`); `ai/write`; `ai/technical-review`; `ai/citation-suggestions`; `sections/{id}/review`; `POST quality/analyze`; `POST ai/refine` |
| Transparency | `GET projects/{id}/ai-logs`; `POST ai-logs/{id}/decision` (accept/reject/edit); `GET projects/{id}/transparency` |
| References | `GET/POST projects/{id}/references`; `…/from-doi`; `POST sources/{id}/reference`; `PATCH/DELETE references/{id}`; `POST references/{id}/verify`; `POST …/references/dedupe`; `GET …/references.bib` |
| Evidence | `GET projects/{id}/evidence`; `PATCH evidence/{id}` |
| Reviews | `GET projects/{id}/reviews`; `GET reviews/{id}` |
| Export | `GET templates`; `POST/GET projects/{id}/exports` `{format: docx\|pdf\|latex\|bibtex\|markdown, template}`; `GET exports/{id}/download`; `GET projects/{id}/preview` |
| Handoff | `POST projects/{id}/handoff/preview` and `POST projects/{id}/handoff` (editor or owner); `GET projects/{id}/handoff` and `GET exports/{id}/download` (members) |
| Ops | `GET usage, dashboard, llm/providers, admin/stats`; `GET /health, /health/ready, /metrics` (Prometheus) |

Errors use the format `{"detail": "..."}`. Status codes: 401 unauthenticated, 403 role too low, 404 no project access (no
existence leak), 409 conflicts, 413/415 for invalid uploads, and 429 with `Retry-After`.

Project assessments can opt into `similarity` using the existing assessment queue, snapshot, job configuration and JSON result records. The API pins selected evidence IDs and hashes. The worker verifies them, extracts the original files rather than overlapping indexed chunks, and counts the union of matched manuscript word offsets. No provider or new migration is required for comparison. See [assessment limits and retention](ASSESSMENTS.md#local-comparison-project-snapshots-only).

## 6. Database schema (PostgreSQL 16 + pgvector)

Every table uses UUID primary keys and `created_at`/`updated_at` timestamps, with foreign keys set to `ON DELETE CASCADE` (or `SET NULL` for authorship).
The migration lives in `backend/alembic/versions/`.

Migration `0006` adds nullable `research_projects.thesis_profile` (JSONB). Full theses use the `thesis` layout and an editable starter outline; existing `thesis_chapter` projects remain papers. Only the approach and language from the profile enter the project brief. Optional degree, department, institution, supervisors and date are used on thesis title pages. The 100,000-word planning limit is independent of generation, review and assessment limits.

Migration `0007` adds nullable `research_sections.parent_id`, leaving existing sections at the root. Structural edits lock the project row and persist preorder in `position`. `services/section_tree.py` derives thesis numbering and inherited chapter roles without changing titles. Body headings support nine Word levels; abstract, keywords and references stay unnumbered at the root. Papers retain flat ordering.

Preview and export each call `build_paper_doc` on saved data. Markdown, DOCX, PDF and LaTeX share `PaperDoc.section_groups()` and citation order, including manual bibliography text and appendices. DOCX uses a refreshable contents field. ReportLab `multiBuild` collects thesis headings and page numbers across passes. Thesis LaTeX uses the `report` class, explicit outline numbers and contents entries, and preformatted citations and references in the project style. Compilation is external; the ZIP includes a separate BibTeX file. Empty manual lists are omitted. `check_manuscript` uses the same ordered sections and references to flag stale reviews. Applied planning rules are warnings, not layout instructions. AI disclosure reports recorded use and section decisions, not author approval or reference verification.

Migration `0008` backfills existing uploads as `evidence` or `style`. Apply migrations and replace all document workers and API instances **before** enabling the new upload UI: old workers treat non-style uploads as evidence. Downgrade is blocked while new-purpose documents exist. Only evidence produces sources and chunks. `outline_data` holds a bounded note excerpt or guideline suggestions and warnings; the document list excludes note text. Outline run `params` record `note_ids`, `confirmed_rules` (including document, page and passage) and `manual_rules`. The API and worker both validate ownership, readiness, purpose, match to stored suggestions and conflicting values. Only selected note excerpts and rule names/values enter the planner, not the guideline passages.

Migration `0009` adds `source_documents.imported_at`. Editor-only `projects/{id}/drafts/{document_id}` endpoints serve the original, preview structure and accept corrected sections. Import locks the project and draft, adds author versions and marks completion in one transaction. No existing content is replaced. The draft remains in private storage until explicitly deleted, never indexed as evidence. The standalone rewrite pipeline is independent.

Migration `0010` adds project-owned `source_sets` (named collections and fixed chat selections) and `source_messages` (question, answer claims, evidence snapshots and optional parent note IDs). `saved_at` marks a message as a note without duplicating provenance. Apply this migration before enabling the notebook. Previously indexed PDFs may have cross-page chunks; reprocess them for single-page locators.

Migration `0011` adds nullable `document_exports.package_revision`. Apply before running the updated API or workers. `services/handoff.py` hashes the saved checklist revision, coverage and human judgment, byline, disclosure and unresolved comment identities/timestamps. A separate preview token binds the revision to the chosen format, anonymity option, decisions and supplement contents. Freeze requires explicit confirmation and a matching preview; a mismatch returns 409. Rendering runs in a thread during the request, not as a queued re-read of live text. Each package gets a new private storage key. History compares its stored revision with the current state without regenerating the file.

ZIP entries are allowlisted: manuscript, BibTeX, dated checklist and explicitly supplied UTF-8 supplements. The checklist exposes summary counts and statuses rather than internal comments, evidence passages, notes or reviewer identities. Anonymous mode filters recognized identity sections and byline details, uses generic filenames, checks DOCX/PDF author metadata and warns about possible text matches. It is not comprehensive de-identification.

Migration `0012` adds `manuscript_assets`. Apply it before running the updated API and workers. Each placement pins an immutable version (`data-asset`); references target the logical item (`data-xref`). Saves and restores validate project ownership and one placement per logical item. Editors can create versions; project members can read them. PNG/JPEG uploads are oriented and re-encoded as private PNGs without source metadata. Metadata-only revisions reuse the image key. Table rows are stored with the version details.

`PaperDoc` numbers figures and tables independently in saved order and appends generated entries to thesis list text. Markdown embeds PNG data, DOCX and PDF embed images, and LaTeX ZIPs include the pinned files under `assets/`. The handoff revision includes placed image hashes so a missing or changed file invalidates an earlier preview. Anonymous mode does not redact image content or attribution.

Editable flows use an optional `diagram` object in the existing asset details JSON. The browser parses explicit steps, generates SVG from fixed geometry and escaped label text, and rasterizes the preview to PNG. No provider is called. Saving sends the structured source and PNG together, not SVG markup. The API validates the bounded diagram schema, requires approval and a fresh image on every diagram revision, and normalizes the image as for uploads. It does not independently establish agreement between the image and source. Saved PNG downloads use the stored image; standalone SVG is regenerated from the source.

Chat validates membership and inclusion before retrieval. Vector queries and fallback are restricted to those IDs. The last three turns provide context, not evidence. The model supplies a label and supporting quote per claim; the server checks the exact substring and builds locators from the supplied evidence. Unresolved answers cannot be saved. Introductions use only selected note excerpts. Brief transfer checks the destination project, revalidates sources and original documents and locks the section before appending labelled notes. Removing a source does not erase historical message snapshots.

| Table | Purpose / key columns |
|---|---|
| users | email (unique), Argon2 hash, role, training_consent |
| refresh_tokens | token_hash, family_id (rotation/reuse detection), expires/revoked |
| subscriptions | plan (free/pro/team), monthly token and project limits |
| research_projects | brief, citation_style, template, voice_profile, literature_matrix, research_gaps, allow_paid_models |
| project_authors | user ↔ project role (owner/editor/reviewer/viewer), contribution |
| research_sources | provider metadata, DOI, abstract, analysis, themes, `embedding vector(768)` (HNSW) |
| source_documents | uploaded PDF/DOCX/TXT/MD: sha256 (idempotent per project and purpose), storage key, extraction status, purpose, outline_data, style-reference consent |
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
| document_exports | format, template, status, storage key, warnings, optional frozen package revision |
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

### Optional research connectors

HumanScriptAI does not currently use an MCP client or expose an MCP server. Search uses the fixed `SEARCHERS` registry in `services/academic/search.py`. `SearchScope` rejects unknown fields and prevents mixing library-only searches with external providers. `test_library_only_search_and_discovery_never_expand_scope` covers project isolation and provider selection. Library-only discovery still runs analysis through the configured model router.

The following are requirements for a future integration, not current capabilities:

- **Search as a client:** Allow only an approved provider and read-only search operation, not its entire [tool catalog](https://docs.consensus.app/mcp-tools/overview). Show the query and filters before transfer. Never attach project context implicitly. Do not contact the connector in library-only or local-only mode. Report provider failures separately from empty results and require author selection before saving returned records.
- **Share as a server:** Require an expiring, revocable grant from the project owner naming the client, project, record IDs and permitted metadata fields. A project role alone is not a grant. Recheck membership, grant and record ownership on every read. Never expose notes, drafts, PDFs, private storage links or write operations through a bibliography grant.
- **Before release:** Audit grant, read, denial and revocation events without manuscript text. Verify that cross-project requests, removed records, revoked or expired grants and lost membership prevent further access. Confirm that disabling the integration preserves native search and export.

## 8. Performance and reliability

- Async I/O end to end (FastAPI, asyncpg pool, httpx). Long work runs on Celery (`ai` and `io` queues, with priorities) and never blocks requests.
- Runs are idempotent (`idempotency_key`), and document processing is idempotent by sha256. Tasks use `acks_late` and retry with backoff on connection errors.
- Redis caches academic search responses and DOI lookups. Embeddings are generated in batches.
- Prometheus `/metrics` covers request latency, LLM calls, tokens, cost, failures and task outcomes. Logs are structured JSON (structlog).
