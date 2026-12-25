"use client";
import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { useWorkspaceStore } from "@/stores/workspace";
import { outputApi, useReviews } from "@/lib/api/output";
import { qk } from "@/lib/api/keys";
import { formatDate } from "@/lib/utils";
import type { JsonObject } from "@/lib/types";

const foci = [
  ["", "General consistency"], ["scientific", "Scientific soundness"], ["argument", "Argument critique"],
  ["technical", "Technical consistency"], ["structure", "Missing sections"], ["chapter", "Chapter strengths and weaknesses"],
  ["readability", "Readability"], ["peer", "Peer-style summary"], ["language", "Language and consistency"],
  ["custom", "Custom feedback"],
];
const batch = z.object({
  status: z.enum(["pending", "failed", "reviewed"]), error: z.string().optional(),
  summary: z.string().nullish(),
});
const report = z.object({
  metrics: z.object({
    status: z.enum(["pending", "partial", "interrupted", "finished"]),
    manifest: z.array(z.object({ id: z.string(), title: z.string(), version: z.number(), hash: z.string() })),
    batches: z.array(batch.extend({ section_id: z.string(), start: z.number(), end: z.number() })),
    comparisons: z.array(batch), stale: z.array(z.string()), added: z.array(z.string()), questions_changed: z.boolean(),
    focus: z.string().nullish(), instructions: z.string().optional(),
  }),
  issues: z.array(z.object({
    category: z.string(), message: z.string(), suggestion: z.string(),
    severity: z.string().optional(), impact: z.string().optional(), uncertainty: z.string().optional(),
    replacement: z.string().optional(), advisory: z.string().optional(), decision: z.enum(["accept", "reject"]).optional(),
    anchors: z.array(z.object({ section_id: z.string(), version: z.number(), start: z.number(), quote: z.string() })),
  })),
});

export function useCoverageReport(projectId: string, id?: string) {
  return useQuery({
    queryKey: [...qk.projects.reviews(projectId, "coverage"), id],
    enabled: !!id, refetchOnMount: "always", staleTime: 0,
    queryFn: async () => report.parse(await outputApi.review(id!)),
  });
}

export function CoveragePanel({ projectId, canRun, running, start }: {
  projectId: string; canRun: boolean; running: boolean; start: (params: JsonObject) => void;
}) {
  const history = useReviews(projectId, "coverage");
  const [selected, setSelected] = useState("");
  const [focus, setFocus] = useState("");
  const [instructions, setInstructions] = useState("");
  const id = selected || history.data?.[0]?.id;
  const detail = useCoverageReport(projectId, id);
  const metrics = detail.data?.metrics;
  const stale = metrics && (!!metrics.stale.length || metrics.questions_changed);
  const run = (retry?: string) => {
    setSelected("");
    start({ mode: "coverage", ...(retry ? { retry_id: retry } : {
      ...(focus && { focus }), ...(focus === "custom" && { instructions: instructions.trim() }),
    }) });
  };
  return (
    <section id="coverage" className="mb-6 scroll-mt-20 space-y-3 rounded-lg border p-4 text-sm" aria-label="Manuscript coverage">
      <h2 className="text-base font-semibold">Section-by-section review</h2>
      <p>Reviews saved section text in batches of up to 9,000 characters. Cross-section checks compare selected
        quotations, not every pair of passages. Long drafts can require many model calls. No overall score.</p>
      {canRun && <div className="flex flex-wrap items-center gap-2">
        <select aria-label="Review focus" className="max-w-full rounded-md border bg-background p-2"
          value={focus} onChange={(e) => setFocus(e.target.value)}>
          {foci.map(([value, label]) => <option value={value} key={value}>{label}</option>)}
        </select>
        {focus === "custom" && <Textarea aria-label="Custom feedback instructions" maxLength={1000}
          value={instructions} onChange={(e) => setInstructions(e.target.value)} placeholder="What should the reviewer examine?" />}
        <Button disabled={running || (focus === "custom" && !instructions.trim())}
          onClick={() => run()}>Review saved sections</Button>
      </div>}
      <div className="flex flex-wrap items-center gap-2">
        {!!history.data?.length && <select className="max-w-full rounded-md border bg-background p-2"
          aria-label="Coverage history" value={id} onChange={(e) => setSelected(e.target.value)}>
          {history.data.map((r) => <option key={r.id} value={r.id}>{formatDate(r.created_at, true)} · {r.summary}</option>)}
        </select>}
        {id && <Button variant="outline" disabled={detail.isFetching} onClick={() => detail.refetch()}>Check for changes</Button>}
      </div>
      {(history.isError || detail.isError) && <p role="alert">Could not load coverage. Refresh before relying on this report.</p>}
      {detail.isLoading && <p>Loading coverage…</p>}
      {metrics && <>
        {metrics.focus && <p>Reviewed for: {foci.find(([key]) => key === metrics.focus)?.[1]} {metrics.instructions}</p>}
        {stale && <p role="alert" className="text-warning">Stale report: the outline, saved text or research questions changed.
          Start a new review. Findings below refer to earlier versions.</p>}
        {!!metrics.added.length && <p>Added since review (not assessed): {metrics.added.join("; ")}</p>}
        {metrics.status === "interrupted" && <p role="alert">Review interrupted. Unfinished batches were not assessed.</p>}
        <p>{metrics.batches.filter((b) => b.status === "reviewed").length}/{metrics.batches.length} text batches reviewed.
          {" "}Cross-section comparison: {metrics.comparisons.some((b) => b.status === "failed") ? "failed"
            : metrics.status !== "finished" ? "incomplete" : metrics.comparisons.length ? "reviewed excerpts" : "not applicable"}.</p>
        {canRun && !stale && !detail.isError && metrics.status !== "finished" &&
          <Button variant="outline" disabled={running || detail.isFetching} onClick={() => run(id)}>
            Retry failed and unfinished batches
          </Button>}
        <ul className="max-h-80 divide-y overflow-auto">
          {metrics.manifest.map((s) => {
            const parts = metrics.batches.filter((b) => b.section_id === s.id);
            const reviewed = parts.filter((b) => b.status === "reviewed").length;
            const status = metrics.stale.includes(s.id) ? "stale" : !parts.length ? "skipped (empty)"
              : parts.some((b) => b.status === "failed") ? "failed" : reviewed === parts.length ? "reviewed" : "pending";
            return <li key={s.id} className="py-1">
              {s.title} · v{s.version} · <strong>{status}</strong> {parts.length > 0 && `(${reviewed}/${parts.length})`}
              {parts.filter((b) => b.summary).map((b) => <p key={b.start} className="mt-1 text-muted-foreground">
                Characters {b.start + 1}–{b.end}: {b.summary}
              </p>)}
              {parts.filter((b) => b.error).map((b) => <p key={b.start} className="text-destructive">
                Characters {b.start + 1}–{b.end}: {b.error}
              </p>)}
            </li>;
          })}
        </ul>
        {metrics.comparisons.map((b, i) => b.error && <p key={i} role="alert">Comparison {i + 1}: {b.error}</p>)}
        {metrics.comparisons.some((b) => b.summary) && <details>
          <summary>Excerpt comparison summaries</summary>
          {metrics.comparisons.map((b, i) => b.summary && <p key={i} className="mt-2">{i + 1}. {b.summary}</p>)}
        </details>}
        <h3 className="font-medium">Findings to verify ({detail.data?.issues.length})</h3>
        {detail.data?.issues.map((issue, i) => <article key={i} className="space-y-1 border-l-2 pl-3">
          <p><strong>{issue.category}</strong> · {issue.severity} · {issue.message}</p>
          {issue.anchors.map((a, j) => <blockquote key={j} className="text-muted-foreground">
            {metrics.manifest.find((s) => s.id === a.section_id)?.title} · v{a.version}, character {a.start + 1}: “{a.quote}”
          </blockquote>)}
          {issue.impact && <p>Impact: {issue.impact}</p>}
          <p>Suggestion: {issue.suggestion}</p>
          {issue.uncertainty && <p>Uncertainty: {issue.uncertainty}</p>}
          {issue.advisory && <p>{issue.advisory}</p>}
          {issue.replacement && <p>Proposed text: {issue.replacement}</p>}
          {issue.decision && <p>{issue.decision === "accept" ? "Accepted" : "Rejected"}</p>}
          {!stale && issue.anchors[0] && <Link className="inline-block text-primary underline"
            href={`/projects/${projectId}/write?section=${issue.anchors[0].section_id}&review=${id}`}
            onClick={() => useWorkspaceStore.getState().setRightTab("quality")}>Inspect in Write → Quality</Link>}
        </article>)}
      </>}
    </section>
  );
}
