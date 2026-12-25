"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Download, FileCode2, FileText, FileType2, Library, RefreshCw, ScrollText } from "lucide-react";
import { toast } from "sonner";
import { outputApi, useCreateExport, useExports, usePreview, useTemplates } from "@/lib/api/output";
import { useProject } from "@/lib/api/projects";
import { useProjectId } from "@/hooks/use-project-id";
import type { ExportFormat, ExportOut, TemplateKey } from "@/lib/types";
import { errorMessage } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { ErrorState } from "@/components/common/empty-state";
import { StatusDot } from "@/components/common/status-dot";
import { TransparencyCard } from "./transparency-card";
import { HandoffPanel } from "./handoff-panel";
import { MarkdownPreview } from "./markdown-preview";
import { cn, downloadBlob, humanize, newIdempotencyKey, relativeTime } from "@/lib/utils";

const FORMATS: { value: ExportFormat; label: string; icon: typeof FileText; hint: string }[] = [
  { value: "docx", label: "Word (DOCX)", icon: FileText, hint: "Editable manuscript" },
  { value: "pdf", label: "PDF", icon: FileType2, hint: "Print-ready preview" },
  { value: "latex", label: "LaTeX", icon: FileCode2, hint: ".tex + .bib bundle" },
  { value: "bibtex", label: "BibTeX", icon: Library, hint: "Reference list only" },
  { value: "markdown", label: "Markdown", icon: ScrollText, hint: "Plain-text manuscript" },
];

function ExportRow({ e, revision }: { e: ExportOut; revision?: string | null }) {
  const [busy, setBusy] = useState(false);
  const download = async () => {
    setBusy(true);
    try {
      const { blob, filename } = await outputApi.download(e.id);
      downloadBlob(blob, filename ?? e.filename ?? `manuscript.${e.format}`);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <li className="rounded-md border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <StatusDot status={e.status} />
        <span className="text-sm font-medium uppercase">{e.format}</span>
        <Badge variant="outline">{e.template.toUpperCase()}</Badge>
        <span className="text-xs text-muted-foreground">{relativeTime(e.created_at)}</span>
        <span className="ml-auto">
          {e.status === "ready" ? (
            <Button size="sm" variant="outline" onClick={download} loading={busy}><Download className="mr-1.5 h-3.5 w-3.5" /> Download</Button>
          ) : (
            <Badge variant={e.status === "failed" ? "destructive" : "muted"}>{humanize(e.status)}</Badge>
          )}
        </span>
      </div>
      {e.package_revision && <p className="mt-2 break-all text-xs">
        {e.filename} · {e.package_revision.slice(0, 12)} · {e.package_revision === revision
          ? "Matches current project" : "Checks outdated — previously frozen files unchanged"}
      </p>}
      {e.error && <p className="mt-2 text-sm text-destructive">{e.error}</p>}
      {e.warnings.length > 0 && (
        <ul className="mt-2 space-y-0.5 text-xs text-warning">
          {e.warnings.map((w, i) => <li key={i} className="flex gap-1.5"><AlertTriangle className="h-3.5 w-3.5 shrink-0" />{w}</li>)}
        </ul>
      )}
    </li>
  );
}

function PreviewPanel({ projectId, thesis }: { projectId: string; thesis: boolean }) {
  const [format, setFormat] = useState<"markdown" | "latex">("markdown");
  const preview = usePreview(projectId, format);
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <div>
          <CardTitle className="text-base">Live preview</CardTitle>
          <CardDescription>{thesis ? "Check saved text and section order here. Verify pagination in the downloaded or compiled file." : "Rendered from the saved manuscript."}</CardDescription>
        </div>
        <Button size="sm" variant="ghost" onClick={() => preview.refetch()} aria-label="Refresh preview">
          <RefreshCw className={cn("h-4 w-4", preview.isFetching && "animate-spin")} />
        </Button>
      </CardHeader>
      <CardContent>
        <Tabs value={format} onValueChange={(v) => setFormat(v as "markdown" | "latex")}>
          <TabsList>
            <TabsTrigger value="markdown">Rendered</TabsTrigger>
            <TabsTrigger value="latex">LaTeX source</TabsTrigger>
          </TabsList>
          <div className="mt-3">
            {preview.isLoading ? (
              <div className="space-y-2"><Skeleton className="h-6 w-1/2" /><Skeleton className="h-4" /><Skeleton className="h-4 w-5/6" /></div>
            ) : preview.error ? (
              <ErrorState error={preview.error} onRetry={() => preview.refetch()} />
            ) : preview.data ? (
              <>
                {preview.data.warnings.length > 0 && (
                  <ul className="mb-3 space-y-0.5 rounded-md border border-warning/40 bg-warning/10 p-2 text-xs">
                    {preview.data.warnings.map((w, i) => <li key={i} className="flex gap-1.5"><AlertTriangle className="h-3.5 w-3.5 shrink-0 text-warning" />{w}</li>)}
                  </ul>
                )}
                <TabsContent value="markdown" className="mt-0">
                  <article className="prose prose-sm max-h-[36rem] max-w-none overflow-y-auto rounded-md border bg-background p-6 font-serif dark:prose-invert">
                    <MarkdownPreview content={preview.data.content} />
                  </article>
                </TabsContent>
                <TabsContent value="latex" className="mt-0">
                  <pre className="max-h-[36rem] overflow-auto rounded-md border bg-muted/40 p-4 text-xs leading-relaxed"><code>{preview.data.content}</code></pre>
                </TabsContent>
              </>
            ) : null}
          </div>
        </Tabs>
      </CardContent>
    </Card>
  );
}

export function ExportView() {
  const projectId = useProjectId();
  const project = useProject(projectId);
  const templates = useTemplates();
  const exports = useExports(projectId);
  const handoff = useQuery({ queryKey: ["projects", projectId, "handoff"],
    queryFn: () => outputApi.handoff(projectId), staleTime: 0, refetchOnWindowFocus: true });
  const create = useCreateExport(projectId);
  const [template, setTemplate] = useState<TemplateKey | null>(null);
  const [pending, setPending] = useState<ExportFormat | null>(null);

  const savedTemplate = project.data?.template;
  useEffect(() => {
    setTemplate(savedTemplate ? savedTemplate as TemplateKey : null);
  }, [projectId, savedTemplate]);

  const selected = templates.data?.find((t) => t.key === template);
  const thesis = project.data?.paper_type === "thesis";

  const startExport = (format: ExportFormat) => {
    setPending(format);
    create.mutate(
      { format, template, idempotency_key: newIdempotencyKey(`export-${format}`) },
      {
        onSuccess: () => toast.success(`${format.toUpperCase()} export queued`),
        onSettled: () => setPending(null),
      },
    );
  };

  return (
    <PageContainer>
      <PageHeader title="Export Center" description="Review warnings and the AI disclosure before submitting your manuscript."
        actions={<Button variant="outline" asChild>
          <Link href={`/projects/${projectId}/review#submission-checklist`}>Submission checklist</Link>
        </Button>} />
      <div className="grid gap-6 lg:grid-cols-[1fr_22rem]">
        <div className="min-w-0 space-y-6">
          <Card className="border-primary/30 bg-primary/5">
            <CardHeader>
              <CardTitle className="text-base">Download your saved manuscript</CardTitle>
              <CardDescription>
                The preview below is built from your latest saved sections. To get a downloadable file:
                choose template + format, wait until status turns <strong>Ready</strong>, then click
                <strong> Download</strong> in Export history.
              </CardDescription>
            </CardHeader>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle className="text-base">1. Template</CardTitle>
              <CardDescription>{thesis ? "Neutral layout. Change citation style in Edit plan. Check institutional requirements manually." : "Controls layout, citation style and checks."}</CardDescription>
            </CardHeader>
            <CardContent>
              {templates.isLoading ? (
                <div className="grid gap-2 sm:grid-cols-3">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-20" />)}</div>
              ) : templates.error ? (
                <ErrorState error={templates.error} onRetry={() => templates.refetch()} />
              ) : (
                <div role="radiogroup" aria-label="Template" className="grid gap-2 sm:grid-cols-3">
                  {templates.data?.filter((t) => (t.key === "thesis") === thesis).map((t) => (
                    <button
                      key={t.key}
                      type="button"
                      role="radio"
                      aria-checked={template === t.key}
                      onClick={() => setTemplate(t.key)}
                      className={cn(
                        "rounded-lg border p-3 text-left transition-colors hover:bg-secondary/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                        template === t.key && "border-primary bg-primary/5 ring-1 ring-primary",
                      )}
                    >
                      <p className="text-sm font-semibold">{t.name}</p>
                      <p className="text-xs text-muted-foreground">
                        {t.citation_style === "flexible" ? project.data?.citation_style.toUpperCase() : t.citation_style.toUpperCase()} · {t.columns} column{t.columns > 1 ? "s" : ""}
                      </p>
                    </button>
                  ))}
                </div>
              )}
              {selected && (
                <div className="mt-4 space-y-1 rounded-md bg-muted/40 p-3 text-xs">
                  {selected.abstract_max_words && <p>Abstract ≤ {selected.abstract_max_words} words</p>}
                  {(selected.keywords[0] || selected.keywords[1]) && <p>Keywords: {selected.keywords[0] ?? 0}–{selected.keywords[1] ?? "∞"}</p>}
                  {selected.required_sections.length > 0 && <p>Required sections: {selected.required_sections.map(humanize).join(", ")}</p>}
                  <p><span className="font-medium">AI disclosure:</span> {selected.ai_disclosure}</p>
                  {selected.notes && <p className="text-muted-foreground">{selected.notes}</p>}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">2. Format</CardTitle>
              <CardDescription>{thesis ? "PDF includes page numbers and contents. In Word, update the entire contents field. Compile LaTeX at least twice with LuaLaTeX; citations and references are preformatted. Check fonts and lists. Markdown embeds PNGs; BibTeX is references only." : "Exports are generated in the background; download them from the history."}</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-2 sm:grid-cols-3 lg:grid-cols-5">
              {FORMATS.map(({ value, label, icon: Icon, hint }) => (
                <Button
                  key={value}
                  variant="outline"
                  className="h-auto flex-col gap-1 py-3"
                  onClick={() => startExport(value)}
                  loading={pending === value}
                  disabled={!template || (!!pending && pending !== value)}
                >
                  <Icon className="h-5 w-5" />
                  <span className="text-sm">{label}</span>
                  <span className="text-xs font-normal text-muted-foreground">{hint}</span>
                </Button>
              ))}
            </CardContent>
          </Card>

          {project.data && <PreviewPanel key={projectId} projectId={projectId} thesis={thesis} />}
          {project.data && <HandoffPanel key={projectId} projectId={projectId} refresh={() => handoff.refetch()} />}
          <div id="transparency" className="scroll-mt-20"><TransparencyCard projectId={projectId} /></div>
        </div>

        <Card className="h-fit">
          <CardHeader>
            <CardTitle className="text-base">Export history</CardTitle>
          </CardHeader>
          <CardContent>
            <h3 className="mb-2 font-medium">Frozen packages</h3>
            {handoff.isError ? <ErrorState error={handoff.error} onRetry={() => handoff.refetch()} />
              : handoff.isLoading ? <Skeleton className="h-12" />
              : !handoff.data?.packages.length ? <p className="text-sm text-muted-foreground">No packages yet.</p>
              : <ul className="space-y-2">{handoff.data.packages.map((e) =>
                <ExportRow key={e.id} e={e} revision={handoff.data.revision} />)}</ul>}
            <h3 className="mb-2 mt-5 font-medium">Individual exports</h3>
            {exports.isLoading ? (
              <div className="space-y-2">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-14" />)}</div>
            ) : exports.error ? (
              <ErrorState error={exports.error} onRetry={() => exports.refetch()} />
            ) : !exports.data?.length ? (
              <p className="text-sm text-muted-foreground">No exports yet.</p>
            ) : (
              <ul className="space-y-2">{exports.data.map((e) => <ExportRow key={e.id} e={e} />)}</ul>
            )}
          </CardContent>
        </Card>
      </div>
    </PageContainer>
  );
}
