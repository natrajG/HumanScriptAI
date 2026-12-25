"use client";
import { useState } from "react";
import { History, RotateCcw } from "lucide-react";
import { useRestoreVersion, useVersion, useVersions } from "@/lib/api/projects";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Skeleton } from "@/components/ui/skeleton";
import { ConfirmDialog } from "@/components/common/confirm-dialog";
import { ErrorState } from "@/components/common/empty-state";
import { ManuscriptPreview } from "@/components/editor/manuscript-preview";
import { cn, formatDate, humanize } from "@/lib/utils";
import { useSectionEditorContext } from "./workspace-context";

const SOURCE_VARIANT: Record<string, "accent" | "secondary" | "muted" | "outline"> = {
  ai_generate: "accent",
  ai_edit: "accent",
  restore: "outline",
  author: "secondary",
};

export function VersionsSheet({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const ctl = useSectionEditorContext();
  const { section } = ctl;
  const versions = useVersions(section.id, open);
  const [selected, setSelected] = useState<string | undefined>();
  const [confirm, setConfirm] = useState(false);
  const [compare, setCompare] = useState(false);
  const detail = useVersion(section.id, selected);
  const restore = useRestoreVersion(section.project_id, section.id);

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent className="flex w-full flex-col sm:max-w-3xl">
        <SheetHeader>
          <SheetTitle className="flex items-center gap-2"><History className="h-4 w-4" /> Version history</SheetTitle>
          <SheetDescription>
            {section.title} · current version {ctl.version}. Restoring creates a new version; nothing is lost.
          </SheetDescription>
        </SheetHeader>
        <div className="mt-4 grid min-h-0 flex-1 gap-4 md:grid-cols-[16rem_1fr]">
          <ScrollArea className="min-h-0 rounded-md border md:h-full">
            {versions.isLoading ? (
              <div className="space-y-2 p-2">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-12" />)}</div>
            ) : versions.error ? (
              <ErrorState error={versions.error} onRetry={() => versions.refetch()} />
            ) : !versions.data?.length ? (
              <p className="p-3 text-sm text-muted-foreground">No saved versions yet.</p>
            ) : (
              <ul className="p-1">
                {versions.data.map((v) => (
                  <li key={v.id}>
                    <button
                      type="button"
                      onClick={() => setSelected(v.id)}
                      aria-pressed={selected === v.id}
                      className={cn(
                        "w-full rounded-md px-2.5 py-2 text-left text-sm hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                        selected === v.id && "bg-secondary",
                      )}
                    >
                      <span className="flex items-center justify-between gap-2">
                        <span className="font-medium">v{v.version}</span>
                        <Badge variant={SOURCE_VARIANT[v.change_source] ?? "muted"}>{humanize(v.action ?? v.change_source)}</Badge>
                      </span>
                      <span className="block text-xs text-muted-foreground">{formatDate(v.created_at, true)}</span>
                      {v.summary && <span className="block truncate text-xs text-muted-foreground">{v.summary}</span>}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </ScrollArea>
          <div className="flex min-h-0 flex-col rounded-md border">
            {!selected ? (
              <p className="p-4 text-sm text-muted-foreground">Select a version to preview it.</p>
            ) : detail.isLoading ? (
              <div className="space-y-2 p-4"><Skeleton className="h-4 w-3/4" /><Skeleton className="h-4" /><Skeleton className="h-4 w-5/6" /></div>
            ) : detail.data ? (
              <>
                <div className="flex items-center justify-between border-b px-3 py-2">
                  <span className="text-sm font-medium">Version {detail.data.version}</span>
                  <Button size="sm" variant="ghost" aria-pressed={compare} onClick={() => setCompare(!compare)}>
                    {compare ? "Single view" : "Compare with editor"}
                  </Button>
                  {ctl.canEdit && (
                    <Button size="sm" variant="outline" onClick={() => setConfirm(true)}>
                      <RotateCcw className="mr-1.5 h-3.5 w-3.5" /> Restore
                    </Button>
                  )}
                </div>
                <ScrollArea className="min-h-0 flex-1 px-4">
                  <div className={cn(compare && "grid gap-4 lg:grid-cols-2")}>
                    <div className="min-w-0">
                      {compare && <h3 className="mt-3 font-medium">Saved v{detail.data.version}</h3>}
                      <ManuscriptPreview projectId={section.project_id} html={detail.data.content_html ?? ""} label={`Version ${detail.data.version} preview`} />
                    </div>
                    {compare && <div className="min-w-0">
                      <h3 className="mt-3 font-medium">Current editor (including unsaved edits)</h3>
                      <ManuscriptPreview projectId={section.project_id} html={ctl.editor?.getHTML() ?? section.content_html} label="Current editor preview" />
                    </div>}
                  </div>
                </ScrollArea>
              </>
            ) : (
              <ErrorState error={detail.error} onRetry={() => detail.refetch()} />
            )}
          </div>
        </div>
        <ConfirmDialog
          open={confirm}
          onOpenChange={setConfirm}
          title={`Restore version ${detail.data?.version ?? ""}?`}
          description="The editor content will be replaced with this version. Your current text remains in the history."
          confirmLabel="Restore"
          loading={restore.isPending}
          onConfirm={async () => {
            if (!selected) return;
            await ctl.flush();
            restore.mutate(selected, {
              onSuccess: (sec) => {
                void ctl.reloadFromServer(sec);
                setConfirm(false);
                onOpenChange(false);
              },
            });
          }}
        />
      </SheetContent>
    </Sheet>
  );
}
