"use client";
import { useState } from "react";
import { z } from "zod";
import { useProjectId } from "@/hooks/use-project-id";
import { useProjectPermissions } from "@/hooks/use-can-edit";
import { useWorkflowRun } from "@/hooks/use-workflow-run";
import { useLiterature, useSources } from "@/lib/api/research";
import { qk } from "@/lib/api/keys";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { RunProgress } from "@/components/common/run-progress";
import { ErrorState } from "@/components/common/empty-state";
import { DiscoveryDialog } from "@/components/projects/discovery-dialog";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Skeleton } from "@/components/ui/skeleton";
import { Badge } from "@/components/ui/badge";
import { SearchPanel } from "./search-panel";
import { SourceNotebook } from "./source-notebook";
import { ResearchGraph } from "./research-graph";
import { LibraryTable } from "./library-table";
import { LiteratureMatrix } from "./literature-matrix";
import { GapCards } from "./gap-cards";
import { UploadsPanel } from "./uploads-panel";

const discoveryResult = z.object({
  library_only: z.boolean(), providers: z.array(z.string()), queries: z.array(z.string()),
  year_from: z.number().nullable(), year_to: z.number().nullable(), undated_count: z.number(),
  records_found: z.number(), analyzed: z.number(), synthesis_source_ids: z.array(z.string()),
  search_errors: z.record(z.string(), z.string()),
});

export function LiteratureView() {
  const id = useProjectId();
  const { canEdit } = useProjectPermissions(id);
  const lit = useLiterature(id);
  const sources = useSources(id);
  const [tab, setTab] = useState("library");
  const [selection, setSelection] = useState<string[]>([]);
  const discovery = useWorkflowRun(id, "discovery", [qk.projects.sources(id), qk.projects.literature(id), qk.projects.detail(id), qk.projects.list()]);
  const active = discovery.runs.data?.some((r) => r.status === "queued" || r.status === "running");
  const latest = discoveryResult.safeParse(discovery.latest?.result).data;
  const pendingGaps = lit.data?.gaps.filter((g) => (g.status ?? "hypothesis") === "hypothesis").length ?? 0;

  return (
    <PageContainer>
      <PageHeader
        title="Literature Library"
        description="Find, screen and analyse literature. Every record links back to its source so you can verify it."
        actions={canEdit && <DiscoveryDialog onStart={discovery.start} loading={discovery.starting} disabled={active} />}
      />
      {discovery.runId && <RunProgress runId={discovery.runId} onDone={discovery.onDone} />}
      {latest && (
        <div className="space-y-1 rounded-md border p-3 text-sm">
          <p>Latest discovery: {latest.library_only ? "Included library" : latest.providers.join(", ")} · {latest.year_from ?? "Any"}–{latest.year_to ?? "Any"}</p>
          <p>{latest.records_found} matched · {latest.undated_count} undated excluded · {latest.analyzed} newly analysed · {latest.synthesis_source_ids.length} used in synthesis</p>
          {Object.entries(latest.search_errors).map(([name, error]) => (
            <p className="text-warning" key={name}>{name}: {error}</p>
          ))}
          {!latest.synthesis_source_ids.length && <p className="text-warning">No synthesis this run. Any saved matrix and gaps are from earlier work.</p>}
          <details>
            <summary>Queries and synthesis sources</summary>
            <p>{latest.queries.join("; ") || "All included sources within the selected dates"}</p>
            <ul>{latest.synthesis_source_ids.map((id) => (
              <li key={id}>{sources.data?.find((source) => source.id === id)?.title ?? id}</li>
            ))}</ul>
          </details>
        </div>
      )}
      <Tabs value={tab} onValueChange={(next) => { setSelection([]); setTab(next); }}>
        <TabsList className="h-auto flex-wrap">
          <TabsTrigger value="library">Library {sources.data && <Badge variant="muted" className="ml-1.5">{sources.data.length}</Badge>}</TabsTrigger>
          <TabsTrigger value="search">Search</TabsTrigger>
          <TabsTrigger value="graph">Research graph</TabsTrigger>
          <TabsTrigger value="notebook">Source chat &amp; notes</TabsTrigger>
          <TabsTrigger value="matrix">Literature matrix</TabsTrigger>
          <TabsTrigger value="gaps">Gap hypotheses {pendingGaps > 0 && <Badge variant="warning" className="ml-1.5">{pendingGaps}</Badge>}</TabsTrigger>
          <TabsTrigger value="uploads">Uploads</TabsTrigger>
        </TabsList>
        <TabsContent value="library" className="mt-4"><LibraryTable projectId={id} canEdit={canEdit} /></TabsContent>
        <TabsContent value="search" className="mt-4"><SearchPanel projectId={id} canEdit={canEdit} /></TabsContent>
        <TabsContent value="graph" className="mt-4">
          <ResearchGraph key={id} projectId={id} canEdit={canEdit}
            onChoose={(ids) => { setSelection(ids); setTab("notebook"); }} />
        </TabsContent>
        <TabsContent value="notebook" className="mt-4">
          <SourceNotebook key={id} projectId={id} canEdit={canEdit} initialSelection={selection} />
        </TabsContent>
        <TabsContent value="matrix" className="mt-4">
          {lit.error ? <ErrorState error={lit.error} onRetry={() => lit.refetch()} /> : lit.data ? <LiteratureMatrix data={lit.data} /> : <Skeleton className="h-64" />}
        </TabsContent>
        <TabsContent value="gaps" className="mt-4">
          {lit.data ? <GapCards projectId={id} gaps={lit.data.gaps} previous={lit.data.matrix.prior_decisions}
            rows={lit.data.rows} canEdit={canEdit} /> : <Skeleton className="h-40" />}
        </TabsContent>
        <TabsContent value="uploads" className="mt-4"><UploadsPanel projectId={id} canEdit={canEdit} /></TabsContent>
      </Tabs>
    </PageContainer>
  );
}
