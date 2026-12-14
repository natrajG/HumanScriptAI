# Assessment workspace: implementation and limitations

## Separate responsibilities

`services/assessment/indicators.py` implements the `Detector` protocol as a local
descriptive baseline. It does not call any generation model or vendor detector.
`quality.py` evaluates a documented academic checklist. Neither engine edits the
document or incorporates the other engine's output.

Indicators display **Indeterminate (experimental)**, not a calibrated authorship
category. At least 200 eligible English words are required for document measurements
and 80 for paragraph measurements. Sentence lengths are descriptive. There is no
validated highlight or probability; clicking measurements only navigates the source.
Language declarations/script checks are weak checks, not language identification.
All domains/proficiency groups remain unvalidated.

## Input versions, exclusions and privacy

One AssessmentSnapshot holds the exact extracted text, SHA-256, page/paragraph/
sentence offsets, source identifiers and frozen reference/evidence context. Two
AssessmentJobs share this snapshot without duplicating its text. Saved section
versions and current autosaves are distinguished: the exact hash is always stored.
Reports do not silently follow later edits to manuscript text or references.

All routes reuse existing authentication/project role checks. A standalone snapshot
belongs only to its creator; project reports follow current project membership.
Reviewers can assess; project owners can delete project assessment inputs.
Deletion cascades reports and feedback. Project deletion cascades its assessments.
Access, submissions, deletion, exports, feedback and rubric creation create AuditLog
events without the paper text. No production data enters the offline ML pipeline.

PDF/DOCX/TXT/MD uploads reuse existing parsers and validation. DOCX uses existing
python-docx with compressed archive bounds; macros are rejected. PDF extraction
errors stop assessment instead of returning partial success. Limits are 20 MB,
250 PDF pages, 200,000 extracted characters, 5,000 segments and a configurable word
limit. DOCX pagination, OCR, images, text boxes and footnotes are not reconstructed.
Automatic exclusions are heuristic and conservative. Review the preview; exclude
missed content or correct extraction by creating a new pasted-text input.
Offsets refer to Unicode code points of extracted text, not editor DOM or PDF pixels.

Local development uses existing Compose networking/storage. This enhancement does
not add TLS, antivirus, disk encryption or backup encryption. Operators must provide
those controls before a production rollout. It does not claim that the existing
upload validator is a malware scanner.

## Rubric `academic-checklist-1`

| Dimension | Automated criteria | Unassessed scope |
|---|---|---|
| Language/readability | No sentence >40 words; no listed redundancy phrase (existing metrics helper) | Grammar, spelling, tone, semantic clarity |
| Structure/coherence | Presence of each user-supplied required heading | Argument flow and alignment of claims/objectives/results |
| Research/evidence | Locatable strong-claim warnings; saved matching claim/source-passage records shown, no score | Source entailment, research-gap validity, strength/relevance of evidence |
| Methodology/reproducibility | Existing methodology checklist displayed for human review, no score | Appropriateness, completeness and correctness of methods |
| Citation integrity | No duplicate structured DOI entries; supplied keyed citations map to references; previously verified metadata matches | Numeric/author-date reference parsing, new metadata lookup, source entailment |
| Technical consistency | No mixed known spelling variants from the existing terminology list | Units, equations, algorithms, complexity and contradictions |
| Submission readiness | Supplied maximum word count | Page layout, venue-specific rules, disclosure completeness and acceptance |

Each assessed dimension is `100 * met checks / assessed checks`. Missing evidence
is Not assessed, not zero. Overall score requires at least four assessed dimensions:
`sum(dimension_score * weight) / sum(assessed weights)`. Default weights are all 1.
These are deliberately narrow checklist scores, **not a validated comprehensive
scientific-quality score**. Four-dimensional coverage is not sufficient evidence of
scientific validity. The UI and exports state each dimension's actual scope.

Admins can create immutable rubric versions through `POST /assessments/rubrics`,
with all seven dimension weights in [0,10] and a coverage gate in [4,7]. Historical
jobs retain their full rubric. These versions configure weights/coverage, not new
criteria or model prompts. Criteria changes require a new engine release/version.

Use the existing Reference Manager for Crossref/OpenAlex metadata lookup and the
existing evidence/quality-review tools for further reviews. A fresh assessment input
captures updated metadata. A valid DOI, source passage, or saved support status does
not mean this assessment independently verified a claim.

## API and job lifecycle

All paths are prefixed `/api/v1/assessments`.

- `GET /metadata`: model card, rubric versions, limits, privacy.
- `POST /snapshots`: capture paste, authorized section/version, project manuscript,
  project SourceDocument, or completed rewrite. Source IDs are server-authorized.
- `POST /uploads`: multipart file and optional project ID; returns an immutable preview.
- `GET /snapshots?project_id=...&limit=30&offset=0`: authorized, paginated history.
- `GET/DELETE /snapshots/{id}`: preview or delete input and its derived reports.
- `POST /snapshots/{id}/jobs`: selected engine(s), language/domain, excluded segment
  IDs, optional required headings/word limit/rubric and `extraction_confirmed:true`.
- `GET /snapshots/{id}/jobs`, `GET /jobs/{id}`: separate status and results.
- `POST /jobs/{id}/cancel`: queued-only cancellation, serialized against worker claim.
- `POST /jobs/{id}/retry`: failed/cancelled or stalled (>5 min), at most three worker attempts.
- `POST /jobs/{id}/feedback`: helpful/incorrect/unclear on a real finding; never training input.
- `GET /jobs/{id}/download?format=pdf|docx|json`: complete independent report.

Submissions serialize per-user quota and idempotency checks. Keys include user,
snapshot, engine/version and full configuration. Reusing the same optional UUID
`run_key` reuses jobs; use a fresh key for an intentional rerun. The UI keeps a key
through request retries and uses a new key after successful submission.
Each engine counts separately against the daily limit. Local assessments use no
paid LLM tokens. All input/analysis endpoints also use existing AI rate limits.

Celery uses the existing `io` queue with an atomic row-lock claim, a 90-second
analysis timeout and 110/120-second worker limits. Terminal statuses are succeeded,
failed or cancelled; only succeeded jobs can export. Short/unsupported-language
reports are successful explanations of non-assessability, never classifier success.
Queue failures persist a visible failed state. Worker death/stalled queue delivery
can be recovered via Retry after five minutes; at most three analysis attempts.
Prometheus task counters and structured duration/status logs reuse existing monitoring.
No model endpoint, GPU, external classifier or automated promotion is configured.

## Offline ML tooling

`backend/ml` is intentionally outside production app imports. It validates declared
provenance, consent/withdrawal, grouped/near-duplicate splits, and trains a reproducible
CPU logistic research candidate. Calibration/threshold choice use validation only;
test results include sample counts, rates with Wilson intervals, AUROC/AUPRC, F1,
Brier/ECE and subgroup/unseen-family measurements. Small/unsupported evidence blocks
release, and even a passing report never promotes a model.

No representative licensed corpus was supplied. Transformer/POS/perplexity/ensemble
experiments, feature ablation, real bias evaluation, independent calibration,
scientific-domain validation and production classifier release remain unimplemented.
See `backend/ml/DATA_CARD.md`; software fixtures are not detector evaluation evidence.

## Validation commands

Backend: existing isolated Postgres/Redis test setup, `python -m pytest tests -q`
and `ruff check app tests ml`. Frontend: `tsc --noEmit`, ESLint, Vitest.
Live E2E: set `E2E_BASE_URL`, `E2E_EMAIL`, `E2E_PASSWORD`, then run
`playwright test e2e/assessments.spec.ts`. Optional
`PLAYWRIGHT_CHROMIUM_EXECUTABLE` selects an already installed Chromium binary.
The E2E uses synthetic text and removes its test project and assessment records.
