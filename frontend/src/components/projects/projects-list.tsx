"use client";
import Link from "next/link";
import { useState } from "react";
import { FilePlus2, FolderKanban, MoreHorizontal, PenLine, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { useDeleteProject, useProjects } from "@/lib/api/projects";
import type { ProjectSummary } from "@/lib/types";
import { useWorkspaceStore } from "@/stores/workspace";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { EmptyState, ErrorState } from "@/components/common/empty-state";
import { ConfirmDialog } from "@/components/common/confirm-dialog";
import { ProjectProgress } from "./project-progress";
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Input } from "@/components/ui/input";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { humanize, relativeTime } from "@/lib/utils";

export function ProjectsList() {
  const { data, isLoading, error, refetch } = useProjects();
  const del = useDeleteProject();
  const [toDelete, setToDelete] = useState<ProjectSummary | null>(null);
  const [filter, setFilter] = useState("");
  const currentId = useWorkspaceStore((s) => s.currentProjectId);
  const setCurrent = useWorkspaceStore((s) => s.setCurrentProject);
  const rows = (data ?? []).filter((p) =>
    `${p.title} ${p.domain} ${p.venue ?? ""}`.toLowerCase().includes(filter.toLowerCase()),
  );

  return (
    <PageContainer>
      <PageHeader
        title="My Research Projects"
        description="Every paper you own or collaborate on."
        actions={
          <>
            {data && data.length > 0 && (
              <Input aria-label="Filter projects" placeholder="Filter…" value={filter} onChange={(e) => setFilter(e.target.value)} className="w-48" />
            )}
            <Button asChild><Link href="/projects/new"><FilePlus2 /> New research paper</Link></Button>
          </>
        }
      />
      {error && <ErrorState error={error} onRetry={() => refetch()} />}
      {isLoading && (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-44" />)}
        </div>
      )}
      {data && data.length === 0 && (
        <EmptyState
          icon={FolderKanban}
          title="No research projects yet"
          description="Start a paper: define your topic and venue, then let the research agents find literature and propose an outline."
          action={<Button asChild><Link href="/projects/new">Create your first paper</Link></Button>}
        />
      )}
      {rows.length > 0 && (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {rows.map((p) => (
            <Card key={p.id} className="flex flex-col transition-colors hover:border-primary/40">
              <CardHeader className="flex-row items-start justify-between gap-2 space-y-0">
                <div className="min-w-0 space-y-1">
                  <CardTitle className="text-base leading-snug">
                    <Link href={`/projects/${p.id}`} onClick={() => setCurrent(p.id)} className="hover:text-primary focus-visible:outline-none focus-visible:underline">
                      {p.title}
                    </Link>
                  </CardTitle>
                  <p className="truncate text-xs text-muted-foreground">{p.domain}</p>
                </div>
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button variant="ghost" size="icon-sm" aria-label={`Actions for ${p.title}`}><MoreHorizontal /></Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuItem asChild><Link href={`/projects/${p.id}/write`} className="gap-2"><PenLine /> Open workspace</Link></DropdownMenuItem>
                    {p.role === "owner" && (
                      <>
                        <DropdownMenuSeparator />
                        <DropdownMenuItem destructive className="gap-2" onSelect={() => setToDelete(p)}><Trash2 /> Delete</DropdownMenuItem>
                      </>
                    )}
                  </DropdownMenuContent>
                </DropdownMenu>
              </CardHeader>
              <CardContent className="flex-1 space-y-3">
                <div className="flex flex-wrap gap-1.5">
                  <Badge variant="outline">{p.template.toUpperCase()}</Badge>
                  {p.venue && <Badge variant="secondary">{p.venue}</Badge>}
                  <Badge variant={p.id === currentId ? "accent" : "muted"}>{humanize(p.role)}</Badge>
                  <Badge variant="muted">{humanize(p.status)}</Badge>
                </div>
                <ProjectProgress project={p} />
              </CardContent>
              <CardFooter className="justify-between text-xs text-muted-foreground">
                <span>{p.sources} sources</span>
                <span>Updated {relativeTime(p.updated_at)}</span>
              </CardFooter>
            </Card>
          ))}
        </div>
      )}
      <ConfirmDialog
        open={!!toDelete}
        onOpenChange={(o) => !o && setToDelete(null)}
        title="Delete this project?"
        description={<>“{toDelete?.title}” and all its sections, sources, references and history will be permanently deleted.</>}
        confirmLabel="Delete project"
        destructive
        loading={del.isPending}
        onConfirm={() =>
          toDelete &&
          del.mutate(toDelete.id, {
            onSuccess: () => {
              toast.success("Project deleted");
              if (currentId === toDelete.id) setCurrent(null);
              setToDelete(null);
            },
          })
        }
      />
    </PageContainer>
  );
}
