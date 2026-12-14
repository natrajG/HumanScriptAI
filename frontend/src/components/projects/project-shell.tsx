"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useProject } from "@/lib/api/projects";
import { useProjectId } from "@/hooks/use-project-id";
import { ApiError } from "@/lib/api-client";
import { EmptyState, ErrorState } from "@/components/common/empty-state";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { FolderX } from "lucide-react";
import { cn } from "@/lib/utils";

const TABS = [
  { href: "", label: "Overview" },
  { href: "/literature", label: "Literature" },
  { href: "/references", label: "References" },
  { href: "/write", label: "Write" },
  { href: "/review", label: "Quality Review" },
  { href: "/assessments", label: "Assessments" },
  { href: "/export", label: "Export" },
];

export function ProjectShell({ children }: { children: React.ReactNode }) {
  const id = useProjectId();
  const pathname = usePathname() ?? "";
  const { data: project, isLoading, error, refetch } = useProject(id);
  const base = `/projects/${id}`;

  if (error) {
    const notFound = error instanceof ApiError && (error.status === 404 || error.status === 403 || error.status === 422);
    return (
      <div className="p-8">
        {notFound ? (
          <EmptyState
            icon={FolderX}
            title="Project not found"
            description="It may have been deleted, or you don't have access."
            action={<Button asChild><Link href="/projects">Back to projects</Link></Button>}
          />
        ) : (
          <ErrorState error={error} onRetry={() => refetch()} />
        )}
      </div>
    );
  }

  return (
    <div className="flex min-h-[calc(100vh-3.5rem)] flex-col">
      <div className="border-b bg-background px-4 md:px-6">
        <div className="flex items-center gap-4 overflow-x-auto">
          <div className="hidden min-w-0 max-w-xs shrink-0 py-2 lg:block">
            {isLoading ? <Skeleton className="h-4 w-40" /> : (
              <p className="truncate text-sm font-semibold" title={project?.title}>{project?.title}</p>
            )}
          </div>
          <nav aria-label="Project sections" className="flex gap-1">
            {TABS.map((t) => {
              const href = `${base}${t.href}`;
              const active = t.href === "" ? pathname === base : pathname.startsWith(href);
              return (
                <Link
                  key={t.label}
                  href={href}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "whitespace-nowrap border-b-2 px-3 py-2.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                    active ? "border-primary text-foreground" : "border-transparent text-muted-foreground hover:text-foreground",
                  )}
                >
                  {t.label}
                </Link>
              );
            })}
          </nav>
        </div>
      </div>
      <div className="flex-1">{children}</div>
    </div>
  );
}
