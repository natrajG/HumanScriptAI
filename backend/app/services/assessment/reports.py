"""Standalone assessment reports using the application's existing export libraries."""

import io
import json
from html import escape


def report_bytes(job, snapshot, fmt: str) -> tuple[bytes, str]:
    report = {
        "title": snapshot.title,
        "assessment_id": str(job.id),
        "engine": job.engine,
        "engine_version": job.engine_version,
        "created_at": job.created_at.isoformat(),
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "content_hash": snapshot.content_hash,
        "source": snapshot.source,
        "configuration": job.configuration,
        "result": job.result,
        "extraction_warnings": snapshot.warnings,
    }
    if fmt == "json":
        return json.dumps(report, indent=2, ensure_ascii=False).encode(), "application/json"
    lines = [
        ("title", f"HumanScriptAI - {job.engine.title()} assessment"),
        ("heading", snapshot.title),
        ("body", f"Assessment {job.id} | Engine {job.engine_version} | {report['finished_at']}"),
        ("body", f"Input SHA-256: {snapshot.content_hash}"),
        ("body", "This report does not establish authorship, scientific truth or detector outcomes."),
        ("heading", "Source and configuration"),
        ("body", json.dumps(snapshot.source, ensure_ascii=False)),
        ("body", json.dumps(job.configuration, ensure_ascii=False)),
    ]
    result = job.result
    for warning in snapshot.warnings + result.get("limitations", []):
        lines.append(("body", warning))
    if job.engine == "similarity":
        score = "Not assessed" if result["percent"] is None else f"{result['percent']}%"
        lines.extend([
            ("heading", f"Local overlap: {score}"),
            ("body", f"Eligible words: {result['eligible_words']}; unique matched words: {result['matched_words']}"),
        ])
        if result["reason"]:
            lines.append(("body", result["reason"]))
        for source in result["sources"]:
            percent = "Not assessed" if source["percent"] is None else f"{source['percent']}%"
            lines.append(("heading", f"{source['filename']}: {percent}"))
            lines.append(("body", f"File {source['id']}; {source['source_words']} source words; "
                          f"{source['matched_words']} matched manuscript words; {source['passage_count']} passages"))
            for match in source["matches"]:
                lines.append(("body", f"{match['segment_id']} ({match['start']}:{match['end']}) - "
                              f"source page/block {match['source_page']} ({match['source_start']}:"
                              f"{match['source_end']}), {match['words']} words: {match['excerpt']}"))
    elif job.engine == "indicators":
        lines.extend(
            [
                ("heading", result["category"]),
                ("body", f"Eligible words: {result['eligible_words']}"),
                ("body", f"Status: {result['status']}; confidence: not calibrated"),
                ("body", json.dumps(result["features"])),
            ]
        )
        for seg in result["segments"]:
            lines.extend(
                [
                    ("heading", f"Segment {seg['segment_id']} - page {seg['page']}"),
                    ("body", json.dumps(seg["features"])),
                ]
            )
    else:
        lines.append(
            (
                "heading",
                "Checklist overall: "
                + str(result["overall_score"] if result["overall_score"] is not None else "Not assessed"),
            )
        )
        lines.append(("body", result["rubric"]["formula"]))
        for d in result["dimensions"]:
            lines.extend(
                [
                    ("heading", f"{d['label']}: {d['score'] if d['score'] is not None else 'Not assessed'}"),
                    ("body", d["reason"]),
                ]
            )
            for c in d["checks"]:
                lines.append(("body", f"{c['criterion']}: {'met' if c['met'] else 'not met'}. {c['evidence']}"))
        for f in result["findings"]:
            lines.extend(
                [
                    ("heading", f"{f['id']} - {f['category']} ({f['method']})"),
                    (
                        "body",
                        f"Location: {f['segment_id'] or 'document'}; page {f['page']}; offsets {f['start']}:{f['end']}",
                    ),
                    ("body", f["message"]),
                    ("body", f["evidence"]),
                    ("body", f["suggestion"]),
                ]
            )
        lines.append(("heading", "Citation metadata and saved evidence (not new claim verification)"))
        for ref in result["references"]:
            lines.append(("body", json.dumps(ref, ensure_ascii=False)))
        for claim in result["evidence_records"]:
            lines.append(("body", json.dumps(claim, ensure_ascii=False)))
    lines.append(("heading", "Excluded content"))
    for excluded in result["excluded"]:
        lines.append(("body", f"{excluded['segment_id']}: {excluded['kind']} ({excluded['words']} words)"))
    buffer = io.BytesIO()
    if fmt == "docx":
        from docx import Document

        doc = Document()
        for kind, value in lines:
            if kind in ("title", "heading"):
                doc.add_heading(value, 0 if kind == "title" else 2)
            else:
                doc.add_paragraph(value)
        doc.save(buffer)
        return buffer.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    styles = getSampleStyleSheet()
    story = []
    for kind, value in lines:
        story.extend(
            [
                Paragraph(
                    escape(value).replace("\n", "<br/>"),
                    styles[{"title": "Title", "heading": "Heading2", "body": "BodyText"}[kind]],
                ),
                Spacer(1, 6),
            ]
        )
    SimpleDocTemplate(buffer).build(story)
    return buffer.getvalue(), "application/pdf"
