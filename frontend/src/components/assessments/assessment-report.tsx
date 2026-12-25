"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { EvidencePdf } from "@/components/literature/evidence-pdf";
import { assessmentsApi, type AssessmentJob, type Finding, type SimilarityResult } from "@/lib/api/assessments";
import { researchApi } from "@/lib/api/research";
import { errorMessage } from "@/lib/api-client";
import { downloadBlob } from "@/lib/utils";

export type ReportTab = "indicators" | "quality" | "citations" | "submission" | "similarity";
export interface DocumentLocation { start: number; end: number; segmentId?: string }

const featureLabels: Record<string, string> = {
  sentence_length_cv: "Sentence length variation (CV)",
  lexical_diversity: "Lexical diversity (MATTR)",
  repeated_fourgram_share: "Repeated four-word phrase share",
  repeated_opening_share: "Repeated sentence opening share",
};

function FeatureValues({ features }: { features: Record<string, number> }) {
  return <dl className="grid grid-cols-2 gap-2 text-xs">
    {Object.entries(features).map(([key, value]) => <div key={key} className="rounded border p-2">
      <dt className="text-muted-foreground">{featureLabels[key] ?? key}</dt>
      <dd className="mt-1 font-mono">{value.toFixed(3)}</dd>
    </div>)}
  </dl>;
}

function FindingCard({ finding: f, jobId, onLocate }: {
  finding: Finding; jobId: string; onLocate: (loc: DocumentLocation) => void;
}) {
  const [sent, setSent] = useState(false);
  const feedback = async (verdict: "helpful" | "incorrect") => {
    try {
      await assessmentsApi.feedback(jobId, f.id, verdict);
      setSent(true);
    } catch (e) { toast.error(errorMessage(e)); }
  };
  return <article className="space-y-2 rounded-md border p-3 text-sm">
    <div className="flex flex-wrap gap-2">
      <Badge variant="outline">{f.method.replaceAll("_", " ")}</Badge>
      <span className="text-xs text-muted-foreground">{f.id} · {f.category}</span>
    </div>
    <p className="font-medium">{f.message}</p>
    {f.evidence && <blockquote className="border-l-2 pl-2 text-xs text-muted-foreground">{f.evidence}</blockquote>}
    <p className="text-xs">{f.suggestion}</p>
    <div className="flex flex-wrap gap-2">
      {f.start !== null && f.end !== null && <Button size="sm" variant="outline"
        onClick={() => onLocate({ start: f.start!, end: f.end!, segmentId: f.segment_id ?? undefined })}>
        Show passage{f.page ? ` (page ${f.page})` : ""}
      </Button>}
      {sent ? <span className="text-xs text-muted-foreground">Feedback saved; not used for training.</span> :
        <><Button size="sm" variant="ghost" onClick={() => feedback("helpful")}>Helpful</Button>
          <Button size="sm" variant="ghost" onClick={() => feedback("incorrect")}>Report incorrect</Button></>}
    </div>
  </article>;
}

function SourcePassages({ source }: { source: SimilarityResult["sources"][number] }) {
  const [passages, setPassages] = useState<string[]>();
  const [loading, setLoading] = useState(false);
  async function open() {
    setLoading(true);
    try {
      const chunks = await researchApi.passages(source.source_id, 500);
      setPassages(chunks.filter(p => p.document_id === source.id).map(p => p.text));
    } catch (e) { toast.error(errorMessage(e)); }
    finally { setLoading(false); }
  }
  return passages ? <details open>
    <summary>Indexed source passages (first 500 chunks per source, may overlap)</summary>
    <div className="max-h-60 space-y-2 overflow-auto">
      {passages.length ? passages.map((text, i) => <p key={i}>{text}</p>) : "No current passages available."}
    </div>
  </details> : <Button size="sm" variant="outline" loading={loading} onClick={open}>View source passages</Button>;
}

export function AssessmentReport({ job, tab, onLocate, onRefresh }: {
  job?: AssessmentJob; tab: ReportTab; onLocate: (loc: DocumentLocation) => void; onRefresh: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const action = async (kind: "retry" | "cancel") => {
    setBusy(true);
    try { await assessmentsApi[kind](job!.id); onRefresh(); }
    catch (e) { toast.error(errorMessage(e)); }
    finally { setBusy(false); }
  };
  const download = async (format: "pdf" | "docx" | "json") => {
    setBusy(true);
    try {
      const { blob, filename } = await assessmentsApi.download(job!.id, format);
      downloadBlob(blob, filename ?? `assessment.${format}`);
    } catch (e) { toast.error(errorMessage(e)); }
    finally { setBusy(false); }
  };
  if (!job) return <p className="py-8 text-sm text-muted-foreground">This engine has not been run for this input.</p>;
  if (job.status !== "succeeded") return <div className="space-y-3 py-4" role="status">
    <p className="font-medium">{job.engine === "indicators" ? "AI Writing Indicators" :
      job.engine === "similarity" ? "Local similarity" : "Academic Quality"}: {job.status}</p>
    {job.error && <p role="alert" className="text-sm text-destructive">{job.error}</p>}
    {["queued", "running"].includes(job.status) && <Progress value={job.progress} />}
    {job.status === "queued" && <Button variant="outline" loading={busy} onClick={() => action("cancel")}>Cancel queued job</Button>}
    {["failed", "cancelled"].includes(job.status) && <Button loading={busy} onClick={() => action("retry")}>Retry assessment</Button>}
    {["queued", "running"].includes(job.status) && <Button variant="ghost" loading={busy} onClick={() => action("retry")}>
      Recover stalled job (after 5 minutes)
    </Button>}
  </div>;
  const result = job.result;
  if (!result) return <p role="alert">Assessment result is missing. Contact support.</p>;
  return <div className="space-y-4">
    <div className="flex flex-wrap items-center gap-2">
      <span className="mr-auto text-xs text-muted-foreground">{job.engine_version} · {new Date(job.finished_at ?? job.created_at).toLocaleString()}</span>
      {(["pdf", "docx", "json"] as const).map(format => <Button key={format} size="sm" variant="outline"
        disabled={busy} onClick={() => download(format)}>{format.toUpperCase()} report</Button>)}
    </div>
    {result.engine === "similarity" ? <>
      <h3 className="font-semibold">Local overlap: {result.percent === null ? "Not assessed" : `${result.percent}%`}</h3>
      {result.reason && <p>{result.reason}</p>}
      <p className="text-sm">{result.eligible_words} eligible words · {result.matched_words} unique matched words ·{" "}
        {result.sources.length} selected files. Not a plagiarism verdict.</p>
      {job.configuration.comparison && <details className="break-all text-xs">
        <summary>Comparison exclusions</summary>
        <p>Quotation segments: {job.configuration.comparison.include_quotations ? "included" : "excluded"} ·
          Bibliography segments: {job.configuration.comparison.include_references ? "included" : "excluded"}</p>
        <p>Unselected eligible file IDs: {job.configuration.comparison.excluded_documents.join(", ") || "none"}</p>
      </details>}
      {result.sources.map(s => <article key={s.id} className="space-y-2 rounded border p-3 text-sm">
        <h4 className="break-all font-medium">{s.filename}: {s.percent === null ? "Not assessed" : `${s.percent}%`}</h4>
        <p>{s.source_words} source words · {s.matched_words} matched manuscript words · {s.passage_count} passages</p>
        <details className="break-all text-xs"><summary>File identity</summary>{s.id} · SHA-256 {s.sha256}</details>
        {s.pdf ? <EvidencePdf projectId={s.project_id} documentId={s.id} /> : <SourcePassages source={s} />}
        {s.matches.map(m => <div key={m.start} className="space-y-1 border-t pt-2">
          <p className="text-xs">{m.segment_id} · {m.words} words · source page/block {m.source_page},
            {" "}characters {m.source_start}–{m.source_end}</p>
          <blockquote className="break-words border-l-2 pl-2">{m.excerpt}</blockquote>
          <Button size="sm" variant="outline" onClick={() => onLocate({ start: m.start, end: m.end, segmentId: m.segment_id })}>
            Show passage (page {m.page})</Button>
          {s.pdf && <EvidencePdf projectId={s.project_id} documentId={s.id} page={m.source_page} />}
        </div>)}
      </article>)}
    </> : result.engine === "indicators" ? <>
      <div className="space-y-2 rounded-lg border border-primary/30 bg-primary/5 p-4">
        <Badge variant="outline">Experimental · not an authorship classifier</Badge>
        <h3 className="font-semibold">{result.category}</h3>
        <p className="text-sm">{result.eligible_words} eligible words · minimum {result.minimum_words}</p>
        <p className="text-sm">{result.status.replaceAll("_", " ")} · Confidence: not calibrated</p>
        <p className="text-xs">Domain coverage: {result.out_of_distribution.replaceAll("_", " ")}.
          No validated AI probability or sentence-level authorship highlights are available.</p>
      </div>
      <FeatureValues features={result.features} />
      {result.segments.map(s => <details key={s.segment_id} className="rounded border p-3">
        <summary className="cursor-pointer text-sm">{s.segment_id} · page {s.page} · descriptive measurements</summary>
        <div className="mt-3 space-y-2">
          <FeatureValues features={s.features} />
          <Button variant="outline" size="sm" onClick={() => onLocate({ start: s.start, end: s.end, segmentId: s.segment_id })}>
            Show measured paragraph
          </Button>
          <div className="flex flex-wrap gap-1">{s.sentence_lengths.map((loc, i) =>
            <button key={loc.start} className="rounded border px-2 py-1 text-xs hover:bg-muted focus-visible:ring-2"
              onClick={() => onLocate({ ...loc, segmentId: s.segment_id })}>
              Sentence {i + 1}: {loc.words} words
            </button>)}</div>
        </div>
      </details>)}
      <h4 className="font-medium">Human review steps</h4>
      <ul className="list-inside list-disc text-sm">{result.human_review_steps.map(s => <li key={s}>{s}</li>)}</ul>
    </> : <>
      {tab === "quality" && <div className="rounded border p-4">
        <h3 className="font-semibold">Academic checklist: {result.overall_score === null ? "Not assessed overall" : `${result.overall_score}/100`}</h3>
        <p className="mt-1 text-xs">{result.assessed_dimensions}/7 dimensions assessable; minimum {result.rubric.minimum_dimensions} required for an overall score.</p>
        <details className="mt-2 text-xs"><summary className="cursor-pointer">Rubric {result.rubric.version} and weighting</summary>
          <p>{result.rubric.formula}</p><pre className="whitespace-pre-wrap">{JSON.stringify(result.rubric.weights, null, 2)}</pre>
        </details>
      </div>}
      {result.dimensions.filter(d => tab === "quality" || d.key === (tab === "citations" ? "citations" : "submission"))
        .map(d => <details key={d.key} className="rounded border p-3" open={tab !== "quality"}>
          <summary className="cursor-pointer text-sm font-medium">{d.label}: {d.score === null ? "Not assessed" : `${d.score}/100`}</summary>
          <p className="mt-2 text-xs text-muted-foreground">{d.reason}</p>
          {d.checks.map(c => <p key={c.criterion} className="mt-2 text-xs">
            <strong>{c.met ? "Met" : "Not met"}: {c.criterion}</strong><br />{c.evidence}
          </p>)}
          {d.review_checklist && <ul className="mt-2 list-inside list-disc text-xs">
            {d.review_checklist.map(c => <li key={c}>{c}</li>)}</ul>}
        </details>)}
      {tab === "citations" && <>
        <p className="text-sm">Metadata verification is not full-text claim verification. No source is silently corrected.</p>
        {!result.references.length && <p className="text-sm text-muted-foreground">
          No structured reference metadata is attached. Use Reference Manager for DOI lookup and verification.
        </p>}
        {result.references.map((r, i) => <article key={i} className="rounded border p-3 text-xs">
          <p className="font-medium">{r.title}</p><p>DOI: {r.doi ?? "Not supplied"}</p>
          <p>Metadata: {r.verification_status} · {r.verified_at ?? "No verification date"}</p>
          <p>Claim support: not verified by this assessment</p>
        </article>)}
        {result.evidence_records.map((c, i) => <details key={i} className="rounded border p-3 text-xs">
          <summary>Saved evidence: {c.status} (not reverified)</summary><p>{c.claim_text}</p>
          <blockquote>{c.source_passage}</blockquote><p>{c.locator}</p>
        </details>)}
      </>}
      {result.findings.filter(f => tab === "quality" || (tab === "citations" ? ["citations", "evidence"].includes(f.category) : f.category === "submission"))
        .map(f => <FindingCard key={f.id} jobId={job.id} finding={f} onLocate={onLocate} />)}
    </>}
    <details className="rounded border p-3 text-xs"><summary className="cursor-pointer">Excluded content ({result.excluded.length} segments)</summary>
      {result.excluded.map(e => <p key={e.segment_id}>{e.segment_id}: {e.kind} · {e.words} words</p>)}
    </details>
    <div className="space-y-2 rounded bg-muted p-3 text-xs">{result.limitations.map(l => <p key={l}>{l}</p>)}</div>
  </div>;
}
