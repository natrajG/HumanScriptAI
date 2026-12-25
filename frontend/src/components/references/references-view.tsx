"use client";
import { useSearchParams } from "next/navigation";
import { Download, Merge, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { useProjectId } from "@/hooks/use-project-id";
import { useProjectPermissions } from "@/hooks/use-can-edit";
import { useWorkflowRun } from "@/hooks/use-workflow-run";
import { referencesApi, useReferenceMutations } from "@/lib/api/references";
import { useProject } from "@/lib/api/projects";
import { qk } from "@/lib/api/keys";
import { errorMessage } from "@/lib/api-client";
import { downloadBlob } from "@/lib/utils";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { RunProgress } from "@/components/common/run-progress";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { AddReferenceDialog, DoiDialog } from "./reference-dialogs";
import { ReferencesTable } from "./references-table";
import { EvidenceMap } from "./evidence-map";

export function ReferencesView() {
  const id = useProjectId();
  const search = useSearchParams();
  const claim = search.get("claim") ?? undefined;
  const cite = search.get("cite") ?? "";
  const { canEdit } = useProjectPermissions(id);
  const { data: project } = useProject(id);
  const { dedupe } = useReferenceMutations(id);
  const verify = useWorkflowRun(id, "verify_references", [qk.projects.references(id)]);
  const verifyActive = verify.runs.data?.some((r) => r.status === "queued" || r.status === "running");

  const exportBib = async () => {
    try {
      const { blob, filename } = await referencesApi.bibtex(id);
      downloadBlob(blob, filename ?? "references.bib");
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  return (
    <PageContainer>
      <PageHeader
        title="Reference Manager"
        description={`Formatted in ${project?.citation_style.toUpperCase() ?? "the project"} style. Only references you add or import from real sources appear here — nothing is invented.`}
        actions={
          <>
            <Button variant="outline" onClick={exportBib}><Download /> .bib</Button>
            {canEdit && (
              <>
                <Button
                  variant="outline"
                  loading={dedupe.isPending}
                  onClick={() => dedupe.mutate(undefined, { onSuccess: (r) => toast.success(r.merged.length ? `Merged ${r.merged.length} duplicates` : "No duplicates found") })}
                >
                  <Merge /> Dedupe
                </Button>
                <Button variant="outline" loading={verify.starting} disabled={verifyActive} onClick={() => verify.start({ only_unverified: false })}>
                  <ShieldCheck /> Verify all
                </Button>
                <AddReferenceDialog projectId={id} />
                <DoiDialog projectId={id} />
              </>
            )}
          </>
        }
      />
      {verify.runId && <RunProgress runId={verify.runId} onDone={verify.onDone} />}
      <Tabs key={`${claim}:${cite}`} defaultValue={claim ? "evidence" : "refs"}>
        <TabsList>
          <TabsTrigger value="refs">References</TabsTrigger>
          <TabsTrigger value="evidence">Evidence map</TabsTrigger>
        </TabsList>
        <TabsContent value="refs" className="mt-4"><ReferencesTable projectId={id} canEdit={canEdit} initialQuery={cite} /></TabsContent>
        <TabsContent value="evidence" className="mt-4"><EvidenceMap projectId={id} canEdit={canEdit} claimId={claim} /></TabsContent>
      </Tabs>
    </PageContainer>
  );
}
