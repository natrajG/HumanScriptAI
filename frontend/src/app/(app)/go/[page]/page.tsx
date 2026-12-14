"use client";
import Link from "next/link";
import { useEffect } from "react";
import { useParams, useRouter } from "next/navigation";
import { FolderKanban } from "lucide-react";
import { useProjects } from "@/lib/api/projects";
import { useWorkspaceStore } from "@/stores/workspace";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { EmptyState } from "@/components/common/empty-state";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { humanize } from "@/lib/utils";

const ALLOWED = new Set(["literature", "references", "write", "review", "export"]);

/** Resolves a project-scoped nav item: redirect to the current project's page, or ask the user to pick one. */
export default function GoPage() {
  const { page } = useParams<{ page: string }>();
  const router = useRouter();
  const currentId = useWorkspaceStore((s) => s.currentProjectId);
  const setCurrent = useWorkspaceStore((s) => s.setCurrentProject);
  const { data, isLoading } = useProjects();
  const target = ALLOWED.has(page) ? page : "";

  useEffect(() => {
    if (currentId) router.replace(`/projects/${currentId}/${target}`);
    else if (data?.length === 1) {
      setCurrent(data[0].id);
      router.replace(`/projects/${data[0].id}/${target}`);
    }
  }, [currentId, data, router, target, setCurrent]);

  const label = page === "write" ? "Writing Workspace" : humanize(page);
  return (
    <PageContainer className="max-w-3xl">
      <PageHeader title={label} description="Choose the research project to open." />
      {isLoading && <Skeleton className="h-40" />}
      {data && data.length === 0 && (
        <EmptyState
          icon={FolderKanban}
          title="You don't have a project yet"
          action={<Button asChild><Link href="/projects/new">Create a research paper</Link></Button>}
        />
      )}
      {data && data.length > 1 && (
        <ul className="divide-y rounded-lg border">
          {data.map((p) => (
            <li key={p.id}>
              <button
                type="button"
                className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                onClick={() => {
                  setCurrent(p.id);
                  router.push(`/projects/${p.id}/${target}`);
                }}
              >
                <span className="font-medium">{p.title}</span>
                <span className="text-xs text-muted-foreground">{p.venue ?? p.domain}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </PageContainer>
  );
}
