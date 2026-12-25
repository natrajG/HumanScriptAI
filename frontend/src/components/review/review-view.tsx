"use client";
import { useMemo, useState } from "react";
import { ChevronDown, ChevronRight, ClipboardCheck, PlayCircle } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { outputApi, useReviews } from "@/lib/api/output";
import { useSectionReview } from "@/lib/api/ai";
import { useSections } from "@/lib/api/projects";
import { qk } from "@/lib/api/keys";
import { useProjectId } from "@/hooks/use-project-id";
import { useWorkflowRun } from "@/hooks/use-workflow-run";
import { useProjectPermissions } from "@/hooks/use-can-edit";
import type { ReviewOut } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { EmptyState, ErrorState } from "@/components/common/empty-state";
import { RunProgress } from "@/components/common/run-progress";
import { ScoreCard, ScoreGrid } from "@/components/common/score-card";
import { IssueList } from "@/components/write/quality-tab";
import { CategoryDetails } from "./category-details";
import { CoveragePanel } from "./coverage-panel";
import { SubmissionPanel } from "./submission-checklist";
import { cn, formatDate } from "@/lib/utils";

export const REVIEW_CATEGORIES: { key: string; label: string; criteria: string }[] = [
  { key: "writing_quality", label: "Writing quality", criteria: "Mean of deterministic readability, concision, variation and transition metrics across sections, weighted by length." },
  { key: "technical_correctness", label: "Technical correctness", criteria: "Share of technical checklist items met (definitions, consistent notation, correct claims about methods)." },
  { key: "research_completeness", label: "Research completeness", criteria: "Required sections present and near target length, plan objectives covered, no open author-input placeholders." },
  { key: "citation_accuracy", label: "Citation accuracy", criteria: "50% references verified against Crossref/OpenAlex + 50% claims supported by their cited passage." },
  { key: "methodology_quality", label: "Methodology quality", criteria: "Share of methodology checklist items met (design, data, baselines, metrics, reproducibility)." },
  { key: "logical_consistency", label: "Logical consistency", criteria: "Checklist of argument flow, claims matching results, consistent terminology." },
  { key: "formatting_compliance", label: "Formatting compliance", criteria: "Template checks: abstract length, keywords, citations resolve, required sections, citation style." },
];

function ReviewReport({ review, previous }: { review: ReviewOut; previous?: ReviewOut }) {
  const [open, setOpen] = useState<string | null>(null);
  const details = review.metrics as Record<string, unknown>;
  return (
    <div className="space-y-6">
      <div className="grid gap-4 md:grid-cols-[16rem_1fr]">
        <ScoreCard label="Checklist score" score={review.scores.overall} previous={previous?.scores.overall} className="md:row-span-2" />
        {review.summary && <p className="text-sm text-muted-foreground">{review.summary}</p>}
      </div>
      <div className="space-y-2">
        {REVIEW_CATEGORIES.map((c) => {
          const expanded = open === c.key;
          const score = review.scores[c.key];
          return (
            <div key={c.key} className="rounded-lg border">
              <button
                type="button"
                className="flex w-full items-center gap-3 p-3 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                aria-expanded={expanded}
                onClick={() => setOpen(expanded ? null : c.key)}
              >
                {expanded ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium">{c.label}</p>
                  <p className="truncate text-xs text-muted-foreground">{c.criteria}</p>
                </div>
                <ScoreCard label={c.label} score={score} previous={previous?.scores[c.key]} size="sm" className="w-28 border-0 p-0" />
              </button>
              {expanded && (
                <div className="border-t p-4">
                  <CategoryDetails details={details?.[c.key]} />
                </div>
              )}
            </div>
          );
        })}
        {"statistics" in (details ?? {}) && (
          <details className="rounded-lg border p-3">
            <summary className="cursor-pointer text-sm font-medium">Statistical review</summary>
            <div className="mt-3"><CategoryDetails details={details.statistics} /></div>
          </details>
        )}
      </div>
      <div>
        <h3 className="mb-2 text-sm font-semibold">Issues ({review.issues.length}) — most severe first</h3>
        <IssueList issues={review.issues} />
      </div>
    </div>
  );
}

function SectionReviewCard({ projectId, canRun }: { projectId: string; canRun: boolean }) {
  const sections = useSections(projectId);
  const [sectionId, setSectionId] = useState<string>("");
  const review = useSectionReview(projectId);
  const r = review.data;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Quick section review</CardTitle>
        <CardDescription>Section writing metrics. AI suggestions use at most the first 9,000 characters and require 60 words.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex gap-2">
          <Select value={sectionId} onValueChange={setSectionId}>
            <SelectTrigger aria-label="Section to review"><SelectValue placeholder="Choose section…" /></SelectTrigger>
            <SelectContent>
              {(sections.data ?? []).map((s) => <SelectItem key={s.id} value={s.id}>{s.number && `${s.number} `}{s.title}</SelectItem>)}
            </SelectContent>
          </Select>
          <Button disabled={!sectionId || !canRun} loading={review.isPending} onClick={() => review.mutate(sectionId)}>Review</Button>
        </div>
        {r && (
          <div className="space-y-3">
            <ScoreGrid
              scores={r.scores}
              criteria={(r.metrics as { criteria?: Record<string, string> }).criteria}
              order={["overall", "readability", "conciseness", "transitions", "evidence_support", "sentence_variation"]}
            />
            <IssueList issues={r.issues} />
          </div>
        )}
      </CardContent>
    </Card>
  );
}

export function ReviewView() {
  const projectId = useProjectId();
  const { canEdit, canComment } = useProjectPermissions(projectId);
  const reviews = useReviews(projectId, "full_qa");
  const wf = useWorkflowRun(projectId, "review", [
    qk.projects.reviews(projectId, "full_qa"), qk.projects.reviews(projectId, "coverage"),
    qk.projects.checklist(projectId),
  ]);
  const running = wf.runs.data?.some((r) => r.status === "queued" || r.status === "running") ?? false;
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const list = useMemo(() => reviews.data ?? [], [reviews.data]);
  const currentId = selectedId ?? list[0]?.id ?? null;
  const idx = list.findIndex((r) => r.id === currentId);
  const detail = useQuery({
    queryKey: ["reviews", currentId],
    queryFn: () => outputApi.review(currentId!),
    enabled: !!currentId,
    initialData: idx >= 0 ? list[idx] : undefined,
  });
  const previous = idx >= 0 ? list[idx + 1] : undefined;

  return (
    <PageContainer>
      <PageHeader
        title="Quality Review"
        description="Checklist scores use selected excerpts (up to 5,000 words per AI checklist; 4,500 for logic), not a verdict on the entire manuscript."
        actions={
          <Button onClick={() => wf.start({})} loading={wf.starting} disabled={!canEdit || running}>
            <PlayCircle className="mr-1.5 h-4 w-4" /> Run checklist review
          </Button>
        }
      />
      {wf.runId && (
        <RunProgress runId={wf.runId} onDone={(run) => { wf.onDone(run); setSelectedId(null); }} className="mb-6" />
      )}
      <SubmissionPanel projectId={projectId} canReview={canComment} />
      <CoveragePanel key={projectId} projectId={projectId} canRun={canComment}
        running={running || wf.starting} start={wf.start} />
      <h2 className="mb-3 font-semibold">Checklist review · selected excerpts</h2>
      <div className="grid gap-6 lg:grid-cols-[1fr_18rem]">
        <div className="min-w-0">
          {reviews.isLoading ? (
            <div className="space-y-3"><Skeleton className="h-24" /><Skeleton className="h-12" /><Skeleton className="h-12" /></div>
          ) : reviews.error ? (
            <ErrorState error={reviews.error} onRetry={() => reviews.refetch()} />
          ) : !list.length ? (
            <EmptyState icon={ClipboardCheck} title="No checklist reviews yet" description="Run a checklist review once your sections have content." />
          ) : detail.data ? (
            <ReviewReport review={detail.data} previous={previous} />
          ) : null}
        </div>
        <div className="space-y-6">
          <Card>
            <CardHeader><CardTitle className="text-base">History</CardTitle></CardHeader>
            <CardContent>
              {!list.length ? (
                <p className="text-sm text-muted-foreground">No previous reviews.</p>
              ) : (
                <ul className="space-y-1">
                  {list.map((r) => (
                    <li key={r.id}>
                      <button
                        type="button"
                        onClick={() => setSelectedId(r.id)}
                        aria-pressed={r.id === currentId}
                        className={cn("flex w-full items-center justify-between rounded-md px-2 py-1.5 text-left text-sm hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring", r.id === currentId && "bg-secondary")}
                      >
                        <span>{formatDate(r.created_at, true)}</span>
                        <span className="font-semibold tabular-nums">{r.scores.overall != null ? Math.round(r.scores.overall) : "—"}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
          <SectionReviewCard projectId={projectId} canRun={canEdit} />
        </div>
      </div>
    </PageContainer>
  );
}
