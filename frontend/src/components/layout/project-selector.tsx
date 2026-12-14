"use client";
import { useEffect } from "react";
import { useParams, usePathname, useRouter } from "next/navigation";
import { Check, ChevronsUpDown, FolderKanban, Plus } from "lucide-react";
import { useProjects } from "@/lib/api/projects";
import { useWorkspaceStore } from "@/stores/workspace";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

export function ProjectSelector() {
  const params = useParams<{ id?: string }>();
  const pathname = usePathname() ?? "";
  const router = useRouter();
  const { data: projects } = useProjects();
  const currentId = useWorkspaceStore((s) => s.currentProjectId);
  const setCurrent = useWorkspaceStore((s) => s.setCurrentProject);
  const routeId = params?.id && params.id !== "new" ? params.id : undefined;

  useEffect(() => {
    if (routeId && routeId !== currentId) setCurrent(routeId);
  }, [routeId, currentId, setCurrent]);

  useEffect(() => {
    if (projects && currentId && !projects.some((p) => p.id === currentId)) setCurrent(null);
  }, [projects, currentId, setCurrent]);

  const current = projects?.find((p) => p.id === (routeId ?? currentId));

  const select = (id: string) => {
    setCurrent(id);
    const m = pathname.match(/^\/projects\/[^/]+\/([^/]+)/);
    router.push(m && routeId ? `/projects/${id}/${m[1]}` : `/projects/${id}`);
  };

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" className="min-w-0 max-w-[18rem] justify-between gap-2" aria-label="Select project">
          <FolderKanban className="text-muted-foreground" aria-hidden />
          <span className="truncate">{current?.title ?? "Select a project"}</span>
          <ChevronsUpDown className="opacity-50" aria-hidden />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-72">
        <DropdownMenuLabel>Research projects</DropdownMenuLabel>
        {projects?.length === 0 && <p className="px-2 py-1.5 text-sm text-muted-foreground">No projects yet</p>}
        {projects?.map((p) => (
          <DropdownMenuItem key={p.id} onSelect={() => select(p.id)} className="gap-2">
            <Check className={p.id === current?.id ? "opacity-100" : "opacity-0"} aria-hidden />
            <span className="truncate">{p.title}</span>
          </DropdownMenuItem>
        ))}
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => router.push("/projects/new")} className="gap-2">
          <Plus aria-hidden /> New research paper
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
