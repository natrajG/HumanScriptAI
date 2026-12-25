"use client";
import { Fragment, useState } from "react";
import { BookPlus, ChevronDown, ChevronRight, Library, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { useDocuments, useSourceMutations, useSources, usePassages } from "@/lib/api/research";
import type { SourceOut } from "@/lib/types";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Switch } from "@/components/ui/switch";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState } from "@/components/common/empty-state";
import { ConfirmDialog } from "@/components/common/confirm-dialog";
import { SimpleTooltip } from "@/components/ui/tooltip";
import { ExternalLinks, authorLine } from "./external-links";
import { EvidencePdf } from "./evidence-pdf";

function Passages({ projectId, sourceId }: { projectId: string; sourceId: string }) {
  const { data, isLoading, error } = usePassages(sourceId);
  const docs = useDocuments(projectId);
  const pdfs = docs.data?.filter((d) => d.source_id === sourceId && d.purpose === "evidence" &&
    d.status === "ready" && d.content_type === "application/pdf");
  if (error) return <p role="alert">{error.message}</p>;
  if (isLoading) return <Skeleton className="h-12" />;
  if (!data?.length) return <p className="text-xs text-muted-foreground">No full-text passages (upload a PDF to extract them).</p>;
  return (
    <ul className="max-h-60 space-y-2 overflow-y-auto">
      {data.map((p) => (
        <li key={`${p.document_id}:${p.index}`} className="rounded border-l-2 border-primary/40 bg-secondary/40 px-2 py-1 text-xs">
          <p className="font-medium">Passage {p.index + 1}</p>
          {p.page != null && <span className="mr-1 font-medium">p.{p.page}</span>}{p.text}
          {p.document_id && pdfs?.some((d) => d.id === p.document_id) &&
            <EvidencePdf projectId={projectId} documentId={p.document_id} page={p.page} />}
        </li>
      ))}
    </ul>
  );
}

function ThemesEditor({ source, onSave, disabled }: { source: SourceOut; onSave: (themes: string[]) => void; disabled: boolean }) {
  const [value, setValue] = useState(source.themes.join(", "));
  return (
    <Input
      aria-label={`Themes for ${source.title}`}
      className="h-8 text-xs"
      value={value}
      disabled={disabled}
      placeholder="theme, theme"
      onChange={(e) => setValue(e.target.value)}
      onBlur={() => {
        const next = value.split(",").map((t) => t.trim()).filter(Boolean);
        if (next.join("|") !== source.themes.join("|")) onSave(next);
      }}
    />
  );
}

export function LibraryTable({ projectId, canEdit }: { projectId: string; canEdit: boolean }) {
  const { data, isLoading, error, refetch } = useSources(projectId);
  const m = useSourceMutations(projectId);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [toDelete, setToDelete] = useState<SourceOut | null>(null);

  if (error) return <ErrorState error={error} onRetry={() => refetch()} />;
  if (isLoading) return <Skeleton className="h-64" />;
  if (!data?.length) {
    return <EmptyState icon={Library} title="Your library is empty" description="Search for papers, run discovery, or upload PDFs to build your evidence base." />;
  }
  const sorted = [...data].sort((a, b) => (b.relevance_score ?? -1) - (a.relevance_score ?? -1));

  return (
    <>
      <p className="mb-2 text-xs text-muted-foreground">
        {data.filter((s) => s.included).length} of {data.length} sources included in writing context.
      </p>
      <div className="rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-8"><span className="sr-only">Expand</span></TableHead>
              <TableHead>Source</TableHead>
              <TableHead className="w-24">Relevance</TableHead>
              <TableHead className="w-48">Themes</TableHead>
              <TableHead className="w-20">Included</TableHead>
              <TableHead className="w-24"><span className="sr-only">Actions</span></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {sorted.map((s) => {
              const open = expanded === s.id;
              return (
                <Fragment key={s.id}>
                  <TableRow data-state={open ? "selected" : undefined}>
                    <TableCell>
                      <Button size="icon-sm" variant="ghost" aria-expanded={open} aria-label={open ? "Collapse details" : "Expand details"} onClick={() => setExpanded(open ? null : s.id)}>
                        {open ? <ChevronDown /> : <ChevronRight />}
                      </Button>
                    </TableCell>
                    <TableCell className="max-w-md">
                      <p className="font-medium leading-snug">{s.title}</p>
                      <p className="text-xs text-muted-foreground">{authorLine(s.authors)} · {s.year ?? "n.d."}{s.venue ? ` · ${s.venue}` : ""}</p>
                    </TableCell>
                    <TableCell>
                      {s.relevance_score != null ? (
                        <SimpleTooltip content="Semantic similarity between the source and your project topic">
                          <Badge variant={s.relevance_score >= 0.6 ? "success" : s.relevance_score >= 0.4 ? "warning" : "muted"} tabIndex={0}>
                            {Math.round(s.relevance_score * 100)}%
                          </Badge>
                        </SimpleTooltip>
                      ) : <span className="text-xs text-muted-foreground">—</span>}
                    </TableCell>
                    <TableCell>
                      <ThemesEditor source={s} disabled={!canEdit} onSave={(themes) => m.update.mutate({ id: s.id, body: { themes } })} />
                    </TableCell>
                    <TableCell>
                      <Switch
                        checked={s.included}
                        disabled={!canEdit}
                        aria-label={`Include ${s.title}`}
                        onCheckedChange={(included) => m.update.mutate({ id: s.id, body: { included } })}
                      />
                    </TableCell>
                    <TableCell>
                      <div className="flex justify-end gap-1">
                        <SimpleTooltip content="Create reference">
                          <Button
                            size="icon-sm"
                            variant="ghost"
                            disabled={!canEdit}
                            aria-label="Create reference from source"
                            onClick={() => m.toReference.mutate(s.id, { onSuccess: (r) => toast.success(`Reference ${r.cite_key} ready`) })}
                          >
                            <BookPlus />
                          </Button>
                        </SimpleTooltip>
                        <Button size="icon-sm" variant="ghost" disabled={!canEdit} aria-label="Remove source" onClick={() => setToDelete(s)}>
                          <Trash2 />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                  {open && (
                    <TableRow className="hover:bg-transparent">
                      <TableCell />
                      <TableCell colSpan={5} className="space-y-3 pb-4">
                        <ExternalLinks doi={s.doi} url={s.url} pdfUrl={s.pdf_url} />
                        {s.abstract && <p className="text-sm text-muted-foreground">{s.abstract}</p>}
                        <div>
                          <p className="mb-1 text-xs font-medium">Extracted passages</p>
                          <Passages projectId={projectId} sourceId={s.id} />
                        </div>
                      </TableCell>
                    </TableRow>
                  )}
                </Fragment>
              );
            })}
          </TableBody>
        </Table>
      </div>
      <ConfirmDialog
        open={!!toDelete}
        onOpenChange={(o) => !o && setToDelete(null)}
        title="Remove source from library?"
        description={toDelete?.title}
        destructive
        confirmLabel="Remove"
        loading={m.remove.isPending}
        onConfirm={() => toDelete && m.remove.mutate(toDelete.id, { onSuccess: () => setToDelete(null) })}
      />
    </>
  );
}
