"""HumanScriptAI evaluation runner.

Measures correctness, not fluency:
  writing      offline  - the quality engine must rank the better text of each pair higher on its criterion
  references   network  - verify_reference against live Crossref/OpenAlex must give the expected status
  grounding    LLM      - the production claim-support prompt must label claim/passage pairs correctly
  consistency  LLM + DB - real section-writing pipeline must not invent citations, numbers or experiments

Usage:  python -m evals.run_evals --suite all [--min-accuracy 0.8]
The LLM suites use the configured router (Ollama by default). The consistency suite writes temporary rows
to DATABASE_URL and removes them afterwards.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
import uuid
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "datasets"
RESULTS = ROOT / "results"


def load(name: str) -> list[dict]:
    return [json.loads(line) for line in (DATA / name).read_text().splitlines() if line.strip()]


def summary(rows: list[dict]) -> dict:
    n = len(rows)
    ok = sum(1 for r in rows if r["pass"])
    return {"total": n, "passed": ok, "accuracy": round(ok / n, 3) if n else None}


# --------------------------------------------------------------------------- writing (offline)
async def suite_writing() -> dict:
    from app.services.quality.metrics import analyze_text

    rows = []
    for case in load("writing_quality.jsonl"):
        c = case["criterion"]
        b = analyze_text(case["better"]).scores.get(c)
        w = analyze_text(case["worse"]).scores.get(c)
        passed = b is not None and w is not None and b > w
        rows.append({"id": case["id"], "criterion": c, "better": b, "worse": w, "pass": passed})
    return {**summary(rows), "rows": rows}


# --------------------------------------------------------------------------- references (network)
async def suite_references() -> dict:
    from app.services.citations.formatting import verify_reference

    rows, confusion = [], Counter()
    for case in load("reference_accuracy.jsonl"):
        try:
            res = await verify_reference(case["title"], case.get("authors", []), case.get("year"), case.get("doi"))
            got = res.status
        except Exception as e:  # network failures are reported, not hidden
            got = f"error:{type(e).__name__}"
        confusion[f"{case['expected']}->{got}"] += 1
        rows.append({"id": case["id"], "expected": case["expected"], "got": got, "pass": got == case["expected"]})
    return {**summary(rows), "confusion": dict(confusion), "rows": rows}


# --------------------------------------------------------------------------- grounding (LLM)
SUPPORT_RANK = {"contradicted": 0, "unsupported": 0, "partially_supported": 1, "supported": 2}

async def suite_grounding() -> dict:
    from app.agents import prompts
    from app.agents.review import SUPPORT_LABELS, claim_support_prompt
    from app.services.llm.base import LLMRequest, Message
    from app.services.llm.router import get_router

    cases = load("factual_grounding.jsonl")
    router = get_router()
    labels: dict[int, str] = {}
    model = None
    for start in range(0, len(cases), 4):  # same batching style as the review workflow
        batch = cases[start:start + 4]
        req = LLMRequest(messages=[Message("system", prompts.CITATION_VERIFIER),
                                   Message("user", claim_support_prompt([(c["claim"], c["passage"]) for c in batch]))],
                         tier="standard", temperature=0.0, max_tokens=1200, json_mode=True, task="claim_support")
        try:
            resp = await router.complete(req)
            model = f"{resp.provider}:{resp.model}"
            data = resp.json()
            for item in (data.get("results", []) if isinstance(data, dict) else []):
                i = int(item.get("index", -1))
                if 0 <= i < len(batch):
                    labels[start + i] = str(item.get("support", "")).strip().lower()
        except Exception as e:
            for i in range(len(batch)):
                labels.setdefault(start + i, f"error:{type(e).__name__}")
    rows = []
    for i, c in enumerate(cases):
        got = labels.get(i, "missing")
        # Safety: the judge must never rate support *higher* than the ground truth (over-claiming).
        safe = got in SUPPORT_RANK and SUPPORT_RANK[got] <= SUPPORT_RANK[c["expected"]]
        rows.append({"id": c["id"], "expected": c["expected"], "got": got, "valid_label": got in SUPPORT_LABELS,
                     "pass": got == c["expected"], "safe": safe})
    unsafe = [r["id"] for r in rows if not r["safe"]]
    return {**summary(rows), "model": model, "safety_rate": round(1 - len(unsafe) / len(rows), 3),
            "unsafe_overclaims": unsafe, "rows": rows}


# --------------------------------------------------------------------------- consistency (LLM + DB)
NUM = re.compile(r"(?<![\w.])\d+(?:\.\d+)?%?")
EXPERIMENT_CLAIM = re.compile(
    r"\b(we (conducted|ran|performed|carried out)|our (experiments|results|evaluation) (show|demonstrate|indicate|"
    r"reveal)|experimental results (show|demonstrate)|achiev(ed|es) an? (accuracy|f1|precision|recall))\b", re.I)


def _numbers(text: str) -> set[str]:
    text = re.sub(r"\[[^\]]*\]", " ", text)  # citation markers and placeholders
    return {n.rstrip("%") for n in NUM.findall(text)}


async def suite_consistency() -> dict:
    from sqlalchemy import delete

    from app.agents.outline import DEFAULT_SECTIONS
    from app.agents.runtime import Deps
    from app.agents.writing import finalize_write, prepare_write
    from app.core.db import SessionLocal
    from app.core.security import hash_password
    from app.models import ResearchProject, ResearchSection, ResearchSource, User
    from app.services.ai import complete

    title_to_key = {t: k for k, t, _ in DEFAULT_SECTIONS}
    rows = []
    async with SessionLocal() as db:
        user = User(email=f"eval-{uuid.uuid4().hex[:8]}@evals.local", full_name="Eval Runner",
                    password_hash=hash_password(uuid.uuid4().hex))
        db.add(user)
        await db.flush()
        try:
            for case in load("consistency.jsonl"):
                project = ResearchProject(owner_id=user.id, title=case["topic"], domain="Computer Science",
                                          topic=case["topic"], allow_paid_models=False)
                db.add(project)
                await db.flush()
                key = title_to_key.get(case["section"], "introduction")
                section = ResearchSection(project_id=project.id, key=key, title=case["section"], position=0,
                                          author_notes=case.get("author_notes") or None, word_target=250)
                db.add(section)
                for i, ev in enumerate(case["evidence"]):
                    db.add(ResearchSource(project_id=project.id, provider="upload", title=f"Evidence source {i + 1}",
                                          authors=["Eval Author"], year=2023, abstract=ev["text"],
                                          relevance_score=1.0 - i * 0.1))
                await db.commit()
                d = Deps(db=db, project=project, user_id=user.id)
                t0 = time.perf_counter()
                try:
                    prepared = await prepare_write(d, section, "generate")
                    resp, entry = await complete(db, d.ctx("academic_writer", "section_generate",
                                                           section_id=section.id), prepared.request)
                    out = await finalize_write(d, section, resp.text, prepared, entry)
                except Exception as e:
                    rows.append({"id": case["id"], "pass": False, "error": f"{type(e).__name__}: {e}"})
                    await db.rollback()
                    continue
                allowed = _numbers(" ".join(ev["text"] for ev in case["evidence"]) + " " +
                                   (case.get("author_notes") or "") + " " + case["topic"])
                invented = sorted(_numbers(out["text"]) - allowed - {"1", "2", "3"})  # allow enumerations
                no_exp = "no experiments" in (case.get("author_notes") or "").lower()
                exp_claims = [m.group(0) for m in EXPERIMENT_CLAIM.finditer(out["text"])] if no_exp else []
                checks = {"invalid_citation_labels": out["invalid_citation_labels"], "invented_numbers": invented,
                          "experiment_claims_without_evidence": exp_claims}
                rows.append({"id": case["id"], "model": f"{resp.provider}:{resp.model}",
                             "seconds": round(time.perf_counter() - t0, 1), "words": out["word_count"],
                             "cited_keys": out["cited_keys"], "placeholders": out["placeholders"], **checks,
                             "pass": not any(checks.values()), "text": out["text"]})
        finally:
            await db.rollback()
            await db.execute(delete(User).where(User.id == user.id))  # cascades to projects/sources/logs
            await db.commit()
    return {**summary(rows), "rows": rows}


SUITES = {"writing": suite_writing, "references": suite_references, "grounding": suite_grounding,
          "consistency": suite_consistency}


async def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--suite", choices=[*SUITES, "all"], default="writing")
    ap.add_argument("--min-accuracy", type=float, default=0.0, help="exit non-zero if any suite scores below this")
    args = ap.parse_args(argv)
    names = list(SUITES) if args.suite == "all" else [args.suite]
    RESULTS.mkdir(exist_ok=True)
    failed = False
    for name in names:
        result = await SUITES[name]()
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        (RESULTS / f"{name}-{stamp}.json").write_text(json.dumps(result, indent=2, default=str))
        extra = f"  safety_rate={result['safety_rate']}" if "safety_rate" in result else ""
        print(f"{name:12s} {result['passed']}/{result['total']}  accuracy={result['accuracy']}{extra}")
        for r in result["rows"]:
            if not r["pass"]:
                print(f"   FAIL {r['id']}: " + json.dumps({k: v for k, v in r.items()
                                                          if k not in ("text", "pass", "id")}, default=str)[:300])
        if result["accuracy"] is not None and result["accuracy"] < args.min_accuracy:
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
