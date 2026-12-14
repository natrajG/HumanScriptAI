# Assessment enhancement plan

## Discovered architecture and lifecycle

HumanScriptAI is an existing FastAPI/Pydantic/SQLAlchemy async application with PostgreSQL
and pgvector, Alembic migrations (0001-0003), Redis, Celery, private MinIO storage,
Next.js 15/React/TypeScript, TanStack Query, Tailwind and TipTap. Docker Compose runs
NGINX, API, web and workers. Prometheus and structlog are already available.

- JWT authentication, audit events and project roles: `core/deps.py`, `api/v1/auth.py`.
  Reuse `current_user`, `ai_rate_limit`, `load_project`, `load_section` and `audit`.
- Projects own ResearchSections, SectionVersions, SourceDocuments, References and
  EvidenceClaims (`models/entities.py`). Editor saves increment the section version;
  autosaves do not always create a SectionVersion. Assessment must capture an exact
  content hash, not assume every version number has a stored history row.
- Uploads are MIME/signature/size checked, put in private S3, extracted by the worker,
  and stored as overlapping SourceChunks (`research.py`, `documents.py`, `jobs.py`).
  Re-extract original stored files for assessment rather than concatenate overlapping chunks.
- Separate rewrite jobs currently live in Redis for seven days. Capture their output
  as an immutable assessment input, without changing the rewrite workflow.
- `dispatch.py`, `celery_app.py`, and the in-process dispatcher provide job execution.
- `quality/metrics.py` has deterministic writing metrics; `agents/review.py` has
  methodology/technical/statistical checklists; citation metadata verification already
  exists in `services/academic`. Reuse these; do not treat fluent LLM judgments as truth.
- Exports already use python-docx and ReportLab. Assessment reports use those same
  libraries, separate from manuscript exports.
- Existing subscription token accounting applies to LLM calls. Local deterministic
  assessments consume no paid tokens; reuse AI request rate limits and add bounded
  daily assessment-job limits. No new external paper-processing provider.
- Existing storage is private but the local Compose setup does not establish TLS or
  disk encryption. Production operators must supply these; do not claim otherwise.

## Baseline (before modifications)

- Backend: 59 passed, using the existing container and isolated test database/Redis.
  The runtime image lacks pytest; installed existing dev dependencies into a disposable
  container after the missing-package failure.
- Frontend: 23 passed, 1 failed. Existing `login-form.test.tsx` expects no fetch for
  empty login, but mount fetches `/auth/providers`. Leave unrelated test unchanged.

## Integration design

1. Add immutable AssessmentSnapshot inputs shared by two *separate* AssessmentJob
   records/results (indicators and quality), plus versioned QualityRubric records and
   finding feedback. Snapshots reference authorized project/document/section versions
   or a standalone paste/upload/rewrite, retaining one text copy and SHA-256.
   Immutable reports retain engine, rubric and source metadata. Deletion cascades.
2. Add reversible migration 0004. No changes to existing business tables.
3. `/assessments` API: preview/capture inputs, list history, submit independently or
   together, retrieve status/report, cancel queued work, bounded retry, feedback,
   deletion, and PDF/DOCX/JSON exports. Scope idempotency to user, snapshot, engine,
   configuration and version. Re-check access on every route.
4. Use Celery's existing queues, explicit terminal states and atomic job claims.
   No inference on request workers. Freeze inputs before enqueueing. Record dispatch
   failures rather than returning success-shaped empty results.
5. Reuse extraction and add bounded DOCX parsing with existing python-docx. Preview
   text before analysis, retaining paragraph/sentence offsets and page mappings.
   Conservatively exclude references, quotes, headings, code, equations, tables and
   obvious boilerplate; users can exclude uncertain segments.
6. Independent indicator interface: descriptive statistical baseline (variation,
   MATTR, repetition, openings). No LLM generation engine, no forbidden-word detector,
   no raw-logit probability, no authorship highlights. Insufficient text and language/
   domain limitations must be explicit. Classifier/calibration remain unreleased.
7. Academic engine: seven named dimensions, deterministic evidence-based checks
   where defensible, explicit Not assessed for domain judgments without evidence.
   Versioned scoring rules/weights and coverage gate; never combine with indicators.
   Findings include exact offsets, evidence, next action and deterministic/human-review
   provenance. Citation metadata is separate from inspected-source claim support.
8. Add Assessment workspace, standalone and project-scoped: upload/paste/source/
   saved-version/rewrite input, text preview, independent statuses, report tabs,
   finding navigation, history, rerun and downloads. Link from editor and rewrite.
9. Add isolated offline ML provenance/splitting/evaluation tools. No customer data
   export or training connection. Require lawful provenance, explicit consent for
   private inputs, group-safe splits and release gates. No pretrained classifier
   download, GPU, invented metrics or commercial-detector equivalence.

## Dependencies and rollout

No new runtime dependencies or infrastructure. Reuse python-docx, pypdf, ReportLab,
SQLAlchemy, Redis and Celery. Avoid transformers/GPU until a licensed dataset,
model choice and CPU profile justify them. Add documented assessment bounds to
environment examples and Compose. Deploy migration before restarting workers/web.
Downgrade 0004 removes only assessment tables (and their data).

## Risks and explicit limitations

PDF extraction can lose layout; OCR and reliable table/equation recognition are not
available. Review/exclusions are required, offsets refer to extracted snapshot text.
Writing-pattern features are not validated predictors of authorship. No detector
performance claims or automatic publication. Scientific correctness, plagiarism,
full-text entailment and venue compliance cannot be proved by surface metrics.
No representative licensed corpus is supplied: actual transformer training,
calibration, subgroup validation and external release approval remain research work.
Provider outages must remain visible and historical results must not change on edits.

## Test and delivery plan

Test authorization/tenant isolation, immutable hashes/version mapping, excluded text
and offsets, short/non-English input, separate result shapes, deterministic rubric,
missing-information handling, feedback, idempotency, cancellation/retry, failures,
report formats and data deletion. Test dataset provenance, leakage, reproducibility,
metrics and release blocking independently of writing-quality fixtures. Add frontend
report/navigation tests and a live synthetic-document E2E flow. Run targeted tests
then regression suites, typecheck/lint and Docker builds. Document actual outcomes,
remaining limitations and migration commands in the implementation report.
