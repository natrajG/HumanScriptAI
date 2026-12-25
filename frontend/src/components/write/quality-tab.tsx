"use client";
import { useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { AlertCircle, CheckCircle2, Info, Loader2 } from "lucide-react";
import { aiApi } from "@/lib/api/ai";
import { useReviews } from "@/lib/api/output";
import { useCoverageReport } from "@/components/review/coverage-panel";
import { Button } from "@/components/ui/button";
import type { QualityIssue } from "@/lib/types";
import { useDebouncedValue } from "@/hooks/use-debounced-value";
import { Badge } from "@/components/ui/badge";
import { ScoreCard, ScoreGrid } from "@/components/common/score-card";
import { ErrorState } from "@/components/common/empty-state";
import { formatDate, humanize } from "@/lib/utils";
import { reviewRange } from "./use-section-editor";
import { useSectionEditorContext } from "./workspace-context";

export const SEVERITY_RANK: Record<string, number> = { critical: 0, major: 1, minor: 2, info: 3 };
export const sortBySeverity = <T extends { severity?: string }>(issues: T[]): T[] =>
  [...issues].sort((a, b) => (SEVERITY_RANK[a.severity ?? "info"] ?? 4) - (SEVERITY_RANK[b.severity ?? "info"] ?? 4));

export function SeverityBadge({ severity }: { severity?: string }) {
  const v = severity === "critical" || severity === "major" ? "destructive" : severity === "minor" ? "warning" : "muted";
  return <Badge variant={v}>{humanize(severity ?? "info")}</Badge>;
}

export function IssueList({ issues }: { issues: QualityIssue[] }) {
  if (!issues.length)
    return (
      <p className="flex items-center gap-1.5 text-sm text-success"><CheckCircle2 className="h-4 w-4" /> No issues found.</p>
    );
  return (
    <ul className="space-y-2">
      {sortBySeverity(issues).map((iss, i) => (
        <li key={i} className="rounded-md border p-2 text-sm">
          <div className="flex items-center gap-2">
            <SeverityBadge severity={iss.severity} />
            <span className="text-xs text-muted-foreground">{humanize(iss.category)}{iss.section ? ` · ${iss.section}` : ""}</span>
          </div>
          <p className="mt-1">{iss.message}</p>
          {iss.excerpt && <p className="mt-1 border-l-2 pl-2 text-xs italic text-muted-foreground">{iss.excerpt}</p>}
          {iss.suggestion && <p className="mt-1 text-xs"><span className="font-medium">Suggestion:</span> {iss.suggestion}</p>}
        </li>
      ))}
    </ul>
  );
}

export function QualityTab() {
  return <div className="space-y-5">
    <ReviewCorrections />
    <LiveQuality />
  </div>;
}

export function ReviewCorrections() {
  const ctl = useSectionEditorContext();
  const { section, editor } = ctl;
  const history = useReviews(section.project_id, "coverage");
  const params = useSearchParams();
  const [selected, setSelected] = useState(params.get("review") ?? "");
  const id = selected || history.data?.[0]?.id;
  const detail = useCoverageReport(section.project_id, id);
  const data = detail.data;
  const stale = data && (data.metrics.stale.length > 0 || data.metrics.questions_changed ||
    data.metrics.manifest.find((s) => s.id === section.id)?.version !== ctl.version);
  const findings = data?.issues.map((issue, index) => ({ issue, index }))
    .filter(({ issue }) => issue.anchors.some((a) => a.section_id === section.id));
  return <section className="space-y-2 text-sm">
    <h3 className="font-semibold">Review suggestions</h3>
    <Link className="text-primary underline" href={`/projects/${section.project_id}/review`}>Request a focused review</Link>
    {!!history.data?.length && <select aria-label="Review report" className="block w-full rounded border bg-background p-2"
      value={id} onChange={(e) => setSelected(e.target.value)}>
      {history.data.map((r) => <option key={r.id} value={r.id}>{formatDate(r.created_at, true)} · {r.summary}</option>)}
    </select>}
    {(history.isError || detail.isError) && <p role="alert">Could not load review suggestions.</p>}
    {stale && <p role="alert">The draft changed. Request a fresh review before applying suggestions.</p>}
    {data && data.metrics.status !== "finished" && <p>Incomplete report. Finish the review before applying changes.</p>}
    {findings?.length === 0 && <p>No suggestions for this section in this report.</p>}
    {data && findings?.map(({ issue, index }) => {
      const anchor = issue.anchors[0];
      const after = issue.replacement;
      const range = editor && reviewRange(editor, anchor.quote);
      const disabled = ctl.status !== "saved" || detail.isFetching || detail.isError;
      return <article key={index} className="space-y-2 rounded border p-3">
        <p><SeverityBadge severity={issue.severity} /> {humanize(issue.category)}</p>
        <p>{issue.message}</p>
        {issue.impact && <p>Impact: {issue.impact}</p>}
        {issue.anchors.map((a, i) => <blockquote key={i} className="border-l-2 pl-2 text-xs">
          {data.metrics.manifest.find((s) => s.id === a.section_id)?.title} · v{a.version}, character {a.start + 1}: “{a.quote}”
        </blockquote>)}
        <p>{issue.suggestion}</p>
        {issue.uncertainty && <p className="text-xs">Uncertainty: {issue.uncertainty}</p>}
        {issue.advisory && <p>{issue.advisory}</p>}
        {after && <p>Proposed text: <ins>{after}</ins></p>}
        {issue.decision ? <p>{issue.decision === "accept" ? "Accepted" : "Rejected"}</p>
          : after && id && ctl.canEdit && !stale && data.metrics.status === "finished" && <>
            {!range && <p>Cannot isolate one plain-text match. Review manually.</p>}
            <div className="flex flex-wrap gap-1">
              <Button size="sm" variant="outline" disabled={disabled || !range}
                onClick={() => range && editor?.chain().focus().setTextSelection(range).run()}>Select passage</Button>
              <Button size="sm" disabled={disabled || !range}
                onClick={() => ctl.decideFinding(id, index, "accept", anchor.version, anchor.quote, after)}>Accept</Button>
              <Button size="sm" variant="ghost" disabled={disabled}
                onClick={() => ctl.decideFinding(id, index, "reject", anchor.version, anchor.quote, after)}>Reject</Button>
            </div>
          </>}
      </article>;
    })}
  </section>;
}

/** Live, deterministic writing-quality metrics (no LLM) recomputed shortly after typing stops. */
function LiveQuality() {
  const ctl = useSectionEditorContext();
  const text = ctl.getText();
  const debounced = useDebouncedValue(text, 1200);
  const enabled = debounced.trim().length > 0;
  const q = useQuery({
    queryKey: ["quality-analyze", ctl.section.project_id, debounced],
    queryFn: ({ signal }) => aiApi.analyze({ text: debounced.slice(0, 100000), project_id: ctl.section.project_id }, signal),
    enabled,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
    gcTime: 60_000,
    meta: { silent: true },
  });

  if (!enabled) return <p className="text-sm text-muted-foreground">Start writing to see live quality metrics.</p>;
  if (q.error && !q.data) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!q.data) return <p className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" /> Analysing…</p>;

  const { scores, criteria, metrics, issues } = q.data;
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between text-xs text-muted-foreground">
        <span className="flex items-center gap-1"><Info className="h-3.5 w-3.5" /> Deterministic metrics — no AI involved.</span>
        {q.isFetching && <Loader2 className="h-3.5 w-3.5 animate-spin" aria-label="Updating" />}
      </div>
      <ScoreCard label="Overall writing quality" score={scores.overall} criteria={criteria.overall} />
      {scores.overall === null && (
        <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><AlertCircle className="h-3.5 w-3.5" /> At least ~30 words are needed for scores.</p>
      )}
      <ScoreGrid scores={scores} criteria={criteria} exclude={["overall"]} />
      <details className="text-xs">
        <summary className="cursor-pointer font-medium">Raw metrics</summary>
        <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1">
          {Object.entries(metrics).map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-muted-foreground">{humanize(k)}</dt>
              <dd className="text-right tabular-nums">{typeof v === "number" ? Math.round(v * 100) / 100 : "—"}</dd>
            </div>
          ))}
        </dl>
      </details>
      <div>
        <h3 className="mb-2 text-sm font-semibold">Issues</h3>
        <IssueList issues={issues} />
      </div>
    </div>
  );
}
