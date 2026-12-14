# Offline detector research data card

**Current status: no representative training or evaluation corpus is bundled.**
Synthetic test fixtures validate software only; they are not evidence of detector
accuracy. Production uses the uncalibrated descriptive baseline, not a trained
classifier. The academic-quality evaluation uses separate rule fixtures under
`tests/unit/test_assessments.py`, not this detector dataset.

## Input JSONL schema

Each record must supply `id`, `text`, `source_document`, `author_group` (pseudonymous
group identifier or empty if unknown), `derivative_group`, `source`, `license`,
`legal_basis`, `collection_date` (ISO date), `label`, `label_method`, `transformations`
(list), `domain`, `proficiency_group` (only with appropriate lawful basis; unknown
is acceptable but cannot support subgroup claims), `model_family`, `model_version`,
`private`, `training_consent`, and `withdrawn` booleans.

Allowed labels: `human`, `ai`, `human_edited_ai`, `mixed`. Human provenance must be
documented; generation provenance must record the model and version; edited/mixed
text requires documented history. Detector vendors' scores are never ground truth.
Provenance validation does not substitute for legal review of license/permission.
Do not include actual author names or other unnecessary personal information.

There is intentionally no production-document exporter or automatic training
opt-in. A separate, informed consent workflow and human provenance audit are
prerequisites before supplying private documents. Withdrawal marks a record as
withdrawn and excludes it from future corpora; previously trained models require
separate retraining/removal decisions. Do not reuse an old corpus after withdrawal.

## Reproducibility and leakage

`python -m ml.pipeline split corpus.jsonl split.jsonl` groups source documents,
authors, derivatives and near-duplicates (5-token shingles, Jaccard >= 0.85).
The group hash makes 70/15/15 assignments reproducible, not guaranteed balanced.
Up to 5,000 records are supported by the deliberately simple CPU baseline.
Review assignments, label balance and unseen model families before training.

`python -m ml.pipeline train split.jsonl experiment.json --dataset-version corpus-v1`
fits a logistic candidate from statistical features using train only, logistic
calibration and threshold selection using validation only, and evaluation using
test only. Keep the final test set untouched across model selection; reserve
another test set when repeatedly comparing candidates. Outputs contain no text.

## Evaluation and gates

Reports include counts, precision/recall/F1, AUROC, average precision, false-positive
and false-negative rates, Brier/ECE, Wilson intervals for rates, domain/proficiency/
length/model-family groups, unseen model families and descriptive mixed-text
results. Sparse groups block release. The global false-positive upper 95% bound
must be <= 1%, with >=500 examples/class, recall >=0.5 and ECE <=0.05.
Group bounds/counts and unseen-family checks also apply. These are proposed
research gates, not established performance claims.

Even a passing experiment does not activate a production model. Human review,
representative independently collected test data, feature ablation/bias analysis,
additional uncertainty estimates and deployment profiling are required. Transformer,
perplexity, POS and ensemble baselines are not implemented or downloaded. They
require legally appropriate datasets, additional dependencies and measured value.
No model has been trained, calibrated or independently validated by this change.
