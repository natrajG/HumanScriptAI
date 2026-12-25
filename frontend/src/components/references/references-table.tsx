"use client";
import { useState } from "react";
import { BookOpen, MoreHorizontal, ShieldCheck, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { useReferenceMutations, useReferences } from "@/lib/api/references";
import { ApiError, errorMessage } from "@/lib/api-client";
import type { ReferenceOut } from "@/lib/types";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { VerificationBadge } from "@/components/common/verification-badge";
import { ConfirmDialog } from "@/components/common/confirm-dialog";
import { EmptyState, ErrorState } from "@/components/common/empty-state";
import { ExternalLinks } from "@/components/literature/external-links";

const STATUS_FILTERS = ["all", "verified", "unverified", "mismatch", "suspicious", "not_found"] as const;

export function ReferencesTable({ projectId, canEdit, initialQuery = "" }: {
  projectId: string; canEdit: boolean; initialQuery?: string;
}) {
  const { data, isLoading, error, refetch } = useReferences(projectId);
  const m = useReferenceMutations(projectId);
  const [filter, setFilter] = useState<(typeof STATUS_FILTERS)[number]>("all");
  const [q, setQ] = useState(initialQuery);
  const [toDelete, setToDelete] = useState<{ ref: ReferenceOut; force: boolean } | null>(null);
  const [verifying, setVerifying] = useState<string | null>(null);

  if (error) return <ErrorState error={error} onRetry={() => refetch()} />;
  if (isLoading) return <Skeleton className="h-64" />;
  if (!data?.length) {
    return <EmptyState icon={BookOpen} title="No references yet" description="Import by DOI, add manually, or create references from sources in your library." />;
  }
  const counts = data.reduce<Record<string, number>>((acc, r) => ({ ...acc, [r.verification_status]: (acc[r.verification_status] ?? 0) + 1 }), {});
  const rows = data.filter(
    (r) => (filter === "all" || r.verification_status === filter) &&
      `${r.cite_key} ${r.title} ${r.authors.join(" ")} ${r.doi ?? ""}`.toLowerCase().includes(q.toLowerCase()),
  );

  const remove = (ref: ReferenceOut, force: boolean) =>
    m.remove.mutate(
      { id: ref.id, force },
      {
        onSuccess: () => { toast.success(`Deleted ${ref.cite_key}`); setToDelete(null); },
        onError: (e) => {
          if (e instanceof ApiError && e.status === 409 && !force) setToDelete({ ref, force: true });
          else toast.error(errorMessage(e));
        },
      },
    );

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Input aria-label="Filter references" placeholder="Search references…" value={q} onChange={(e) => setQ(e.target.value)} className="w-60" />
        <div className="flex flex-wrap gap-1" role="group" aria-label="Filter by verification status">
          {STATUS_FILTERS.map((s) => (
            <Button key={s} size="sm" variant={filter === s ? "secondary" : "ghost"} onClick={() => setFilter(s)} aria-pressed={filter === s}>
              {s === "all" ? "All" : s.replace("_", " ")} <span className="text-muted-foreground">{s === "all" ? data.length : counts[s] ?? 0}</span>
            </Button>
          ))}
        </div>
      </div>
      <div className="rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-32">Key</TableHead>
              <TableHead>Reference</TableHead>
              <TableHead className="w-36">Verification</TableHead>
              <TableHead className="w-16 text-right">Cited</TableHead>
              <TableHead className="w-12"><span className="sr-only">Actions</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((r) => (
              <TableRow key={r.id} className="align-top">
                <TableCell><code className="rounded bg-secondary px-1.5 py-0.5 text-xs">{r.cite_key}</code></TableCell>
                <TableCell className="space-y-1">
                  <p className="font-serif text-[14px] leading-snug">{r.formatted ?? r.title}</p>
                  <ExternalLinks doi={r.doi} url={r.url} />
                </TableCell>
                <TableCell>
                  <VerificationBadge status={r.verification_status} problems={r.verification_details?.problems} />
                </TableCell>
                <TableCell className="text-right tabular-nums">
                  {r.cited_count > 0 ? <Badge variant="accent">{r.cited_count}</Badge> : <span className="text-muted-foreground">0</span>}
                </TableCell>
                <TableCell>
                  {canEdit && (
                    <DropdownMenu>
                      <DropdownMenuTrigger asChild>
                        <Button size="icon-sm" variant="ghost" aria-label={`Actions for ${r.cite_key}`} disabled={verifying === r.id}><MoreHorizontal /></Button>
                      </DropdownMenuTrigger>
                      <DropdownMenuContent align="end">
                        <DropdownMenuItem
                          className="gap-2"
                          onSelect={() => {
                            setVerifying(r.id);
                            m.verify.mutate(r.id, {
                              onSuccess: (res) => toast.message(`${res.cite_key}: ${res.verification_status.replace("_", " ")}`),
                              onSettled: () => setVerifying(null),
                            });
                          }}
                        >
                          <ShieldCheck /> Verify now
                        </DropdownMenuItem>
                        <DropdownMenuSeparator />
                        <DropdownMenuItem destructive className="gap-2" onSelect={() => setToDelete({ ref: r, force: false })}><Trash2 /> Delete</DropdownMenuItem>
                      </DropdownMenuContent>
                    </DropdownMenu>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <ConfirmDialog
        open={!!toDelete}
        onOpenChange={(o) => !o && setToDelete(null)}
        title={toDelete?.force ? "Reference is cited in the manuscript" : "Delete reference?"}
        description={
          toDelete?.force
            ? `${toDelete.ref.cite_key} is cited in your text. Force-deleting leaves citation markers that will need fixing.`
            : `${toDelete?.ref.cite_key} — ${toDelete?.ref.title}`
        }
        confirmLabel={toDelete?.force ? "Delete anyway" : "Delete"}
        destructive
        loading={m.remove.isPending}
        onConfirm={() => toDelete && remove(toDelete.ref, toDelete.force)}
      />
    </div>
  );
}
