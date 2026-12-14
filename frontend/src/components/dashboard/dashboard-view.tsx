"use client";
import { useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertTriangle, FileText, FilePlus2, FolderKanban, Type, Workflow } from "lucide-react";
import { useDashboard } from "@/lib/api/output";
import { useAuthStore } from "@/stores/auth";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { EmptyState, ErrorState } from "@/components/common/empty-state";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Badge } from "@/components/ui/badge";
import { RunStatusBadge } from "@/components/common/run-progress";
import { ProjectProgress } from "@/components/projects/project-progress";
import { formatNumber, humanize, relativeTime } from "@/lib/utils";
import { UsageCard } from "./usage-card";

function Stat({ icon: Icon, label, value, href }: { icon: typeof FileText; label: string; value: React.ReactNode; href?: string }) {
  const body = (
    <Card className="h-full transition-colors hover:border-primary/40">
      <CardContent className="flex items-center gap-3 p-4">
        <span className="grid h-10 w-10 place-items-center rounded-lg bg-primary/10 text-primary"><Icon className="h-5 w-5" aria-hidden /></span>
        <div>
          <p className="text-xs text-muted-foreground">{label}</p>
          <p className="text-xl font-semibold tabular-nums">{value}</p>
        </div>
      </CardContent>
    </Card>
  );
  return href ? <Link href={href} className="rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">{body}</Link> : body;
}

export function DashboardView() {
  const router = useRouter();
  const user = useAuthStore((s) => s.user);
  useEffect(() => {
    if (user?.role === "admin") router.replace("/admin");
  }, [user?.role, router]);
  const { data, isLoading, error, refetch } = useDashboard();
  const firstName = user?.full_name?.split(" ")[0];

  return (
    <PageContainer>
      <PageHeader
        title={firstName ? `Welcome back, ${firstName}` : "Dashboard"}
        description="An overview of your research papers, workflow runs and AI usage."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button asChild><Link href="/rewrite"><FileText /> Rewrite my paper</Link></Button>
            <Button asChild variant="outline"><Link href="/projects/new"><FilePlus2 /> New research paper</Link></Button>
          </div>
        }
      />
      {error ? <ErrorState error={error} onRetry={() => refetch()} /> : null}
      {isLoading || !data ? (
        !error && (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-20" />)}
            <Skeleton className="h-64 sm:col-span-2" />
            <Skeleton className="h-64 sm:col-span-2" />
          </div>
        )
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Stat icon={FolderKanban} label="Projects" value={formatNumber(data.total_projects)} href="/projects" />
            <Stat icon={Type} label="Words written" value={formatNumber(data.total_words)} />
            <Stat icon={AlertTriangle} label="Unsupported claims" value={formatNumber(data.attention.unsupported_claims)} />
            <Stat icon={FileText} label="Unverified references" value={formatNumber(data.attention.unverified_references)} />
          </div>
          <div className="grid gap-6 lg:grid-cols-5">
            <Card className="lg:col-span-3">
              <CardHeader className="flex-row items-center justify-between space-y-0">
                <CardTitle className="text-base">Recent projects</CardTitle>
                <Button variant="link" size="sm" asChild><Link href="/projects">View all</Link></Button>
              </CardHeader>
              <CardContent>
                {data.projects.length === 0 ? (
                  <EmptyState
                    icon={FolderKanban}
                    title="No research projects yet"
                    description="Create your first paper to start literature discovery and outlining."
                    action={<Button asChild size="sm"><Link href="/projects/new">Create a project</Link></Button>}
                  />
                ) : (
                  <ul className="divide-y">
                    {data.projects.slice(0, 6).map((p) => (
                      <li key={p.id} className="py-3">
                        <Link href={`/projects/${p.id}`} className="group block space-y-2 rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                          <div className="flex items-center justify-between gap-2">
                            <p className="truncate font-medium group-hover:text-primary">{p.title}</p>
                            <span className="shrink-0 text-xs text-muted-foreground">{relativeTime(p.updated_at)}</span>
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            <Badge variant="outline">{p.template.toUpperCase()}</Badge>
                            {p.venue && <Badge variant="secondary">{p.venue}</Badge>}
                            <Badge variant="muted">{p.sources} sources</Badge>
                          </div>
                          <ProjectProgress project={p} />
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>
            <div className="space-y-6 lg:col-span-2">
              <UsageCard usage={data.usage} />
              <Card>
                <CardHeader><CardTitle className="flex items-center gap-2 text-base"><Workflow className="h-4 w-4" /> Recent workflow runs</CardTitle></CardHeader>
                <CardContent>
                  {data.recent_runs.length === 0 ? (
                    <p className="text-sm text-muted-foreground">No runs yet. Start discovery from a project.</p>
                  ) : (
                    <ul className="space-y-2">
                      {data.recent_runs.map((r) => (
                        <li key={r.id} className="flex items-center justify-between gap-2 text-sm">
                          <Link href={`/projects/${r.project_id}`} className="hover:underline">{humanize(r.workflow)}</Link>
                          <span className="flex items-center gap-2 text-xs text-muted-foreground">
                            {relativeTime(r.created_at)} <RunStatusBadge status={r.status} />
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </CardContent>
              </Card>
            </div>
          </div>
        </>
      )}
    </PageContainer>
  );
}
