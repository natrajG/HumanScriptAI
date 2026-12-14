"use client";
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
import { LibraryTable } from "./library-table";
import { LiteratureMatrix } from "./literature-matrix";
import { GapCards } from "./gap-cards";
import { UploadsPanel } from "./uploads-panel";

export function LiteratureView() {
  const id = useProjectId();
  const { canEdit } = useProjectPermissions(id);
  const lit = useLiterature(id);
  const sources = useSources(id);
  const discovery = useWorkflowRun(id, "discovery", [qk.projects.sources(id), qk.projects.literature(id), qk.projects.detail(id), qk.projects.list()]);
  const active = discovery.runs.data?.some((r) => r.status === "queued" || r.status === "running");
  const pendingGaps = lit.data?.gaps.filter((g) => (g.status ?? "hypothesis") === "hypothesis").length ?? 0;

  return (
    <PageContainer>
      <PageHeader
        title="Literature Library"
        description="Find, screen and analyse literature. Every record links back to its source so you can verify it."
        actions={canEdit && <DiscoveryDialog onStart={discovery.start} loading={discovery.starting} disabled={active} />}
      />
      {discovery.runId && <RunProgress runId={discovery.runId} onDone={discovery.onDone} />}
      <Tabs defaultValue="library">
        <TabsList className="flex-wrap">
          <TabsTrigger value="library">Library {sources.data && <Badge variant="muted" className="ml-1.5">{sources.data.length}</Badge>}</TabsTrigger>
          <TabsTrigger value="search">Search</TabsTrigger>
          <TabsTrigger value="matrix">Literature matrix</TabsTrigger>
          <TabsTrigger value="gaps">Gap hypotheses {pendingGaps > 0 && <Badge variant="warning" className="ml-1.5">{pendingGaps}</Badge>}</TabsTrigger>
          <TabsTrigger value="uploads">Uploads</TabsTrigger>
        </TabsList>
        <TabsContent value="library" className="mt-4"><LibraryTable projectId={id} canEdit={canEdit} /></TabsContent>
        <TabsContent value="search" className="mt-4"><SearchPanel projectId={id} canEdit={canEdit} /></TabsContent>
        <TabsContent value="matrix" className="mt-4">
          {lit.error ? <ErrorState error={lit.error} onRetry={() => lit.refetch()} /> : lit.data ? <LiteratureMatrix data={lit.data} /> : <Skeleton className="h-64" />}
        </TabsContent>
        <TabsContent value="gaps" className="mt-4">
          {lit.data ? <GapCards projectId={id} gaps={lit.data.gaps} rows={lit.data.rows} canEdit={canEdit} /> : <Skeleton className="h-40" />}
        </TabsContent>
        <TabsContent value="uploads" className="mt-4"><UploadsPanel projectId={id} canEdit={canEdit} /></TabsContent>
      </Tabs>
    </PageContainer>
  );
}
