"use client";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { AlertCircle, CheckCircle2, Info, Loader2 } from "lucide-react";
import { aiApi } from "@/lib/api/ai";
import type { QualityIssue } from "@/lib/types";
import { useDebouncedValue } from "@/hooks/use-debounced-value";
import { Badge } from "@/components/ui/badge";
import { ScoreCard, ScoreGrid } from "@/components/common/score-card";
import { ErrorState } from "@/components/common/empty-state";
import { humanize } from "@/lib/utils";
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

/** Live, deterministic writing-quality metrics (no LLM) recomputed shortly after typing stops. */
export function QualityTab() {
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
