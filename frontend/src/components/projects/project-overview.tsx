"use client";
import Link from "next/link";
import { BookCheck, ClipboardCheck, ListTree, PenLine } from "lucide-react";
import { useProject, useProjects, useSections } from "@/lib/api/projects";
import { useReferences } from "@/lib/api/references";
import { useExports, useReviews } from "@/lib/api/output";
import { qk } from "@/lib/api/keys";
import { useProjectId } from "@/hooks/use-project-id";
import { useProjectPermissions } from "@/hooks/use-can-edit";
import { useWorkflowRun } from "@/hooks/use-workflow-run";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { RunProgress, RunStatusBadge } from "@/components/common/run-progress";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { WorkflowStepper, type WorkflowStep } from "./workflow-stepper";
import { DiscoveryDialog } from "./discovery-dialog";
import { DraftImportDialog } from "./draft-import-dialog";
import { OutlineInputs } from "./outline-inputs";
import { OutlineProposal } from "./outline-proposal";
import { PlanEditor } from "./plan-editor";
import { AuthorsCard } from "./authors-card";
import { formatNumber, humanize, relativeTime } from "@/lib/utils";
import type { Workflow } from "@/lib/types";

export function ProjectOverview() {
  const id = useProjectId();
  const { data: project, isLoading } = useProject(id);
  const { data: summaries } = useProjects();
  const { data: sections } = useSections(id);
  const { data: references } = useReferences(id);
  const { data: reviews } = useReviews(id);
  const { data: exports } = useExports(id);
  const perms = useProjectPermissions(id);

  const discovery = useWorkflowRun(id, "discovery", [qk.projects.sources(id), qk.projects.literature(id), qk.projects.detail(id), qk.projects.list()]);
  const outline = useWorkflowRun(id, "outline", [qk.projects.sections(id), qk.projects.detail(id)]);
  const review = useWorkflowRun(id, "review", [["projects", id, "reviews"]]);
  const verify = useWorkflowRun(id, "verify_references", [qk.projects.references(id)]);

  if (isLoading || !project) {
    return <PageContainer><Skeleton className="h-10 w-1/2" /><Skeleton className="h-28" /><Skeleton className="h-64" /></PageContainer>;
  }

  const summary = summaries?.find((s) => s.id === id);
  const words = sections?.reduce((n, s) => n + (s.content_text ? s.content_text.split(/\s+/).filter(Boolean).length : 0), 0) ?? summary?.word_count ?? 0;
  const drafted = sections?.filter((s) => s.status === "drafted" || s.status === "approved").length ?? 0;
  const totalSections = sections?.length ?? 0;
  const sourceCount = summary?.sources ?? 0;
  const succeeded = (wf: ReturnType<typeof useWorkflowRun>) => wf.runs.data?.some((r) => r.status === "succeeded") ?? false;
  const running = (wf: ReturnType<typeof useWorkflowRun>) => wf.runs.data?.some((r) => r.status === "queued" || r.status === "running") ?? false;
  const sectionReviews = reviews?.filter((r) => r.section_id) ?? [];
  const fullQa = reviews?.filter((r) => r.kind === "full_qa") ?? [];
  const refsVerified = references?.filter((r) => r.verification_status === "verified").length ?? 0;
  const refsTotal = references?.length ?? 0;
  const readyExports = exports?.filter((e) => e.status === "ready").length ?? 0;
  const base = `/projects/${id}`;
  const thesis = project.paper_type === "thesis";
  const proposal = thesis && outline.latest?.result.proposal && !outline.latest.result.applied_at
    ? outline.latest : undefined;
  const planned = thesis ? outline.runs.data?.some((run) => !!run.result.applied_at) : succeeded(outline);

  const defs = [
    { key: "create", label: "Create", detail: "Project defined", done: true, href: undefined },
    { key: "discovery", label: "Discovery", detail: `${sourceCount} sources`, done: sourceCount > 0 || succeeded(discovery), running: running(discovery), href: `${base}/literature` },
    { key: "outline", label: "Outline", detail: proposal ? "Review proposal" : planned || project.problem_statement ? "Plan ready" : "Not generated",
      done: !proposal && (!!project.problem_statement || !!planned), running: running(outline), href: proposal ? "#outline-proposal" : `${base}/write` },
    { key: "writing", label: "Writing", detail: `${drafted}/${totalSections} sections · ${formatNumber(words)} w`, done: totalSections > 0 && drafted === totalSections, href: `${base}/write` },
    { key: "quality", label: "Quality", detail: `${sectionReviews.length} section reviews`, done: sectionReviews.length > 0, href: `${base}/write` },
    { key: "citations", label: "Citations", detail: `${refsVerified}/${refsTotal} verified`, done: refsTotal > 0 && refsVerified === refsTotal, running: running(verify), href: `${base}/references` },
    { key: "qa", label: "QA", detail: fullQa[0] ? `Overall ${Math.round((fullQa[0].scores.overall as number) ?? 0)}` : "No review yet", done: fullQa.length > 0, running: running(review), href: `${base}/review` },
    { key: "export", label: "Export", detail: `${readyExports} files`, done: readyExports > 0, href: `${base}/export` },
  ];
  const firstOpen = defs.findIndex((d) => !d.done);
  const steps: WorkflowStep[] = defs.map((d, i) => ({
    key: d.key, label: d.label, detail: d.detail, href: d.href,
    state: d.running ? "running" : d.done ? "done" : i === firstOpen ? "active" : "todo",
  }));

  const runCards: { wf: Workflow; title: string; description: string; tracker: ReturnType<typeof useWorkflowRun>; icon: typeof ListTree; action?: React.ReactNode }[] = [
    {
      wf: "discovery", title: "Literature discovery", icon: BookCheck, tracker: discovery,
      description: "Search scholarly indexes, analyse abstracts and propose gap hypotheses.",
      action: <DiscoveryDialog onStart={discovery.start} loading={discovery.starting} disabled={!perms.canEdit || running(discovery)} />,
    },
    {
      wf: "outline", title: "Outline & plan", icon: ListTree, tracker: outline,
      description: thesis ? "Generate a proposal from your plan and literature. Nothing changes until you approve."
        : "Draft the problem statement and a section outline with guidance from your literature.",
      action: <>
        {proposal && <OutlineProposal key={proposal.id} run={proposal} canEdit={perms.canEdit} />}
        <OutlineInputs key={id} projectId={id} onStart={outline.start} loading={outline.starting}
          disabled={!perms.canEdit || running(outline)} />
      </>,
    },
    { wf: "review", title: "Full QA review", icon: ClipboardCheck, tracker: review, description: "Score the manuscript on seven quality dimensions with actionable issues." },
    { wf: "verify_references", title: "Verify references", icon: BookCheck, tracker: verify, description: "Check every reference against Crossref/OpenAlex metadata." },
  ];

  return (
    <PageContainer>
      <PageHeader
        eyebrow={[project.paper_type && humanize(project.paper_type), project.venue].filter(Boolean).join(" · ")}
        title={project.title}
        description={project.topic}
        actions={
          <>
            {perms.canEdit && <DraftImportDialog key={id} projectId={id} thesis={project.paper_type === "thesis"} />}
            {perms.canEdit && <PlanEditor project={project} />}
            <Button asChild><Link href={`${base}/write`}><PenLine /> Open workspace</Link></Button>
          </>
        }
      />
      <WorkflowStepper steps={steps} />
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Research plan</CardTitle>
              <CardDescription>{project.domain} · {project.template.toUpperCase()} template · {project.citation_style.toUpperCase()} citations · target {formatNumber(project.target_word_count)} words</CardDescription>
            </CardHeader>
            <CardContent className="space-y-5 text-sm">
              <div>
                <h3 className="mb-1 font-medium">Problem statement</h3>
                {project.problem_statement ? (
                  <p className="whitespace-pre-line font-serif text-[15px] leading-relaxed">{project.problem_statement}</p>
                ) : (
                  <p className="text-muted-foreground">Not set yet — run the outline workflow or edit the plan.</p>
                )}
              </div>
              <div className="grid gap-5 md:grid-cols-2">
                <div>
                  <h3 className="mb-1 font-medium">Objectives</h3>
                  {project.objectives.length ? (
                    <ol className="list-decimal space-y-1 pl-5">{project.objectives.map((o, i) => <li key={i}>{o}</li>)}</ol>
                  ) : <p className="text-muted-foreground">None yet.</p>}
                </div>
                <div>
                  <h3 className="mb-1 font-medium">Research questions</h3>
                  {project.research_questions.length ? (
                    <ol className="list-decimal space-y-1 pl-5">{project.research_questions.map((o, i) => <li key={i}>{o}</li>)}</ol>
                  ) : <p className="text-muted-foreground">None yet.</p>}
                </div>
              </div>
              {project.keywords.length > 0 && (
                <div className="flex flex-wrap gap-1.5">{project.keywords.map((k) => <Badge key={k} variant="secondary">{k}</Badge>)}</div>
              )}
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <Badge variant={project.allow_paid_models ? "warning" : "success"}>
                  {project.allow_paid_models ? "Paid fallback allowed" : "Local models only"}
                </Badge>
                Updated {relativeTime(project.updated_at)}
              </div>
            </CardContent>
          </Card>

          <div className="grid gap-4 md:grid-cols-2">
            {runCards.map(({ wf, title, description, tracker, icon: Icon, action }) => (
              <Card key={wf} className="flex flex-col">
                <CardHeader className="pb-3">
                  <CardTitle className="flex items-center gap-2 text-sm"><Icon className="h-4 w-4 text-primary" /> {title}</CardTitle>
                  <CardDescription className="text-xs">{description}</CardDescription>
                </CardHeader>
                <CardContent className="mt-auto space-y-3">
                  {tracker.runId ? (
                    <RunProgress runId={tracker.runId} onDone={tracker.onDone} />
                  ) : tracker.latest ? (
                    <p className="flex items-center gap-2 text-xs text-muted-foreground">
                      Last run {relativeTime(tracker.latest.created_at)} <RunStatusBadge status={tracker.latest.status} />
                    </p>
                  ) : null}
                  {action ?? (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => tracker.start(wf === "verify_references" ? { only_unverified: false } : {})}
                      loading={tracker.starting}
                      disabled={!perms.canEdit || running(tracker)}
                    >
                      Run {title.toLowerCase()}
                    </Button>
                  )}
                </CardContent>
              </Card>
            ))}
          </div>
        </div>
        <div className="space-y-6">
          <AuthorsCard projectId={id} isOwner={perms.isOwner} />
          <Card>
            <CardHeader><CardTitle className="text-base">Sections</CardTitle></CardHeader>
            <CardContent>
              <ul className="space-y-1.5 text-sm">
                {sections?.map((s) => (
                  <li key={s.id} className="flex items-center justify-between gap-2">
                    <Link href={`${base}/write?section=${s.id}`} className="truncate hover:text-primary hover:underline">{s.number && `${s.number} `}{s.title}</Link>
                    <Badge variant={s.status === "approved" ? "success" : s.status === "drafted" ? "accent" : "muted"}>{humanize(s.status)}</Badge>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        </div>
      </div>
    </PageContainer>
  );
}
