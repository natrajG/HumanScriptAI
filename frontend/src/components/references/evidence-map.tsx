"use client";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Network } from "lucide-react";
import { useEvidence, useReferences, useUpdateEvidence } from "@/lib/api/references";
import { useSections } from "@/lib/api/projects";
import type { EvidenceStatus } from "@/lib/types";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/common/empty-state";
import { ExternalLinks } from "@/components/literature/external-links";
import { humanize } from "@/lib/utils";

const STATUSES: EvidenceStatus[] = ["supported", "partially_supported", "unsupported", "contradicted", "needs_review", "author_verified"];
const TONE: Record<string, string> = {
  supported: "text-success", author_verified: "text-success", partially_supported: "text-warning",
  needs_review: "text-muted-foreground", unsupported: "text-destructive", contradicted: "text-destructive",
};

export function EvidenceMap({ projectId, canEdit, claimId }: { projectId: string; canEdit: boolean; claimId?: string }) {
  const [selected, setSelected] = useState(claimId);
  const { data, isLoading, error, refetch } = useEvidence(projectId, selected);
  const { data: refs } = useReferences(projectId);
  const { data: sections } = useSections(projectId);
  const update = useUpdateEvidence(projectId);
  if (error) return <ErrorState error={error} onRetry={() => refetch()} />;
  if (isLoading) return <Skeleton className="h-64" />;
  const clear = selected && <Button variant="link" onClick={() => setSelected(undefined)}>Show all claims</Button>;
  if (selected && !data?.length) return <p>This mapping is no longer available. {clear}</p>;
  if (!data?.length) {
    return <EmptyState icon={Network} title="No claims mapped yet" description="When AI-drafted text cites a source, each claim is mapped here with the supporting passage so you can confirm it." />;
  }
  return (
    <div className="rounded-lg border">
      {clear}
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead className="w-1/3">Claim</TableHead>
            <TableHead>Source passage</TableHead>
            <TableHead className="w-52">Status</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {data.map((c) => {
            const ref = refs?.find((r) => r.id === c.reference_id);
            const section = sections?.find((s) => s.id === c.section_id);
            return (
              <TableRow key={c.id} className="align-top">
                <TableCell className="space-y-1">
                  <p className="font-serif text-[14px] leading-snug">{c.claim_text}</p>
                  {section && <p className="text-xs text-muted-foreground">in {section.title}</p>}
                </TableCell>
                <TableCell className="space-y-1">
                  {c.source_passage ? (
                    <blockquote className="border-l-2 border-primary/40 pl-2 text-xs italic text-muted-foreground">
                      {c.source_passage}{c.locator && <span className="not-italic"> ({c.locator})</span>}
                    </blockquote>
                  ) : <p className="text-xs text-muted-foreground">No passage linked</p>}
                  {ref && (
                    <div className="space-y-0.5 text-xs">
                      <p><code className="rounded bg-secondary px-1">{ref.cite_key}</code> {ref.title}</p>
                      <ExternalLinks doi={ref.doi} url={ref.url} />
                    </div>
                  )}
                </TableCell>
                <TableCell>
                  <Select
                    value={c.status}
                    disabled={!canEdit}
                    onValueChange={(v) => update.mutate({ id: c.id, body: { status: v as EvidenceStatus } })}
                  >
                    <SelectTrigger aria-label="Claim status" className={TONE[c.status]}><SelectValue /></SelectTrigger>
                    <SelectContent>
                      {STATUSES.map((s) => <SelectItem key={s} value={s}>{humanize(s)}</SelectItem>)}
                    </SelectContent>
                  </Select>
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}
