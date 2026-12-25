"use client";
import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ArrowRight, FileText, ListTree, PanelRight } from "lucide-react";
import { useProject, useSections } from "@/lib/api/projects";
import { useProjectId } from "@/hooks/use-project-id";
import { useProjectPermissions } from "@/hooks/use-can-edit";
import { useWorkspaceStore } from "@/stores/workspace";
import type { SectionOut } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { EmptyState, ErrorState } from "@/components/common/empty-state";
import { OutlinePanel } from "./outline-panel";
import { EditorPane } from "./editor-pane";
import { RightPanel } from "./right-panel";
import { SectionEditorContext } from "./workspace-context";
import { useSectionEditor } from "./use-section-editor";

function SectionWorkspace({
  projectId, section, canEdit, canComment, outline,
}: { projectId: string; section: SectionOut; canEdit: boolean; canComment: boolean; outline: React.ReactNode }) {
  const ctl = useSectionEditor(projectId, section, canEdit);
  const [outlineOpen, setOutlineOpen] = useState(false);
  const [panelOpen, setPanelOpen] = useState(false);
  return (
    <SectionEditorContext.Provider value={ctl}>
      <div className="flex h-full min-h-0">
        <div className="hidden w-64 shrink-0 lg:block">{outline}</div>
        <div className="flex min-w-0 flex-1 flex-col">
          <div className="flex items-center justify-between border-b px-3 py-2">
            <p className="truncate text-sm text-muted-foreground">Step 4: Writing</p>
            <Button asChild size="sm">
              <Link href={`/projects/${projectId}/review`}>
                Continue to Quality Review <ArrowRight className="ml-1 h-4 w-4" />
              </Link>
            </Button>
          </div>
          <div className="flex items-center gap-2 border-b px-2 py-1 xl:hidden">
            <Button size="sm" variant="ghost" className="lg:hidden" onClick={() => setOutlineOpen(true)}><ListTree className="mr-1.5 h-4 w-4" /> Outline</Button>
            <Button size="sm" variant="ghost" className="ml-auto xl:hidden" onClick={() => setPanelOpen(true)}><PanelRight className="mr-1.5 h-4 w-4" /> Assistant</Button>
          </div>
          <div className="min-h-0 flex-1"><EditorPane canComment={canComment} /></div>
        </div>
        <div className="hidden w-[24rem] shrink-0 xl:block"><RightPanel /></div>
      </div>
      <Sheet open={outlineOpen} onOpenChange={setOutlineOpen}>
        <SheetContent side="left" className="w-72 p-0">
          <SheetTitle className="sr-only">Outline</SheetTitle>
          <div className="h-full pt-10" onClick={(e) => (e.target as HTMLElement).closest("li > button:first-child") && setOutlineOpen(false)}>
            {outline}
          </div>
        </SheetContent>
      </Sheet>
      <Sheet open={panelOpen} onOpenChange={setPanelOpen}>
        <SheetContent className="w-full p-0 sm:max-w-md">
          <SheetTitle className="sr-only">Writing assistant</SheetTitle>
          <div className="h-full pt-10"><RightPanel /></div>
        </SheetContent>
      </Sheet>
    </SectionEditorContext.Provider>
  );
}

export function WriteWorkspace() {
  const projectId = useProjectId();
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const sections = useSections(projectId);
  const project = useProject(projectId);
  const { canEdit, canComment } = useProjectPermissions(projectId);
  const stored = useWorkspaceStore((s) => s.activeSectionByProject[projectId]);
  const setActive = useWorkspaceStore((s) => s.setActiveSection);
  const setCurrentProject = useWorkspaceStore((s) => s.setCurrentProject);
  const list = useMemo(() => sections.data ?? [], [sections.data]);
  const requested = params.get("section");
  const activeId =
    [requested, stored].find((id) => id && list.some((s) => s.id === id)) ?? list[0]?.id ?? null;
  const active = list.find((s) => s.id === activeId) ?? null;

  useEffect(() => setCurrentProject(projectId), [projectId, setCurrentProject]);
  useEffect(() => {
    if (activeId && activeId !== stored) setActive(projectId, activeId);
  }, [activeId, stored, projectId, setActive]);

  const select = (id: string) => {
    setActive(projectId, id);
    router.replace(`${pathname}?section=${id}`, { scroll: false });
  };

  const outline = (
    <OutlinePanel projectId={projectId} sections={sections.data} loading={sections.isLoading} activeId={activeId}
      onSelect={select} canEdit={canEdit} thesis={project.data?.paper_type === "thesis"} />
  );

  return (
    <div className="h-[calc(100vh-6.25rem)] min-h-[32rem]">
      {sections.error ? (
        <div className="p-8"><ErrorState error={sections.error} onRetry={() => sections.refetch()} /></div>
      ) : sections.isLoading ? (
        <div className="flex h-full">
          <div className="hidden w-64 space-y-2 border-r p-3 lg:block">{Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-10" />)}</div>
          <div className="flex-1 space-y-3 p-8"><Skeleton className="h-8 w-1/3" /><Skeleton className="h-4" /><Skeleton className="h-4 w-5/6" /><Skeleton className="h-4 w-4/6" /></div>
        </div>
      ) : !active ? (
        <div className="flex h-full">
          <div className="w-64 shrink-0">{outline}</div>
          <div className="flex-1 p-8">
            <EmptyState
              icon={FileText}
              title="No sections yet"
              description="Generate an outline from your research plan on the project overview, or add a section from the outline panel."
              action={<Button asChild variant="outline"><Link href={`/projects/${projectId}`}>Go to overview</Link></Button>}
            />
          </div>
        </div>
      ) : (
        <SectionWorkspace
          key={active.id}
          projectId={projectId}
          section={active}
          canEdit={canEdit}
          canComment={canComment}
          outline={outline}
        />
      )}
    </div>
  );
}
