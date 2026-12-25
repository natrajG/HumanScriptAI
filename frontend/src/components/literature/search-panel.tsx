"use client";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { AlertTriangle, Check, Plus, Search } from "lucide-react";
import { toast } from "sonner";
import { useSearch, useSourceMutations } from "@/lib/api/research";
import type { PaperRecord } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { SearchScope, useSearchScope } from "./search-scope";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/common/empty-state";
import { ExternalLinks, authorLine } from "./external-links";

const schema = z.object({ query: z.string().trim().min(3, "At least 3 characters").max(300) });

export function SearchPanel({ projectId, canEdit, citation }: {
  projectId: string; canEdit: boolean;
  citation?: {
    selection: () => string;
    onSearch: () => void;
    onCite: (paper: PaperRecord) => void;
    pending: boolean;
  };
}) {
  const search = useSearch(projectId);
  const { add } = useSourceMutations(projectId);
  const scope = useSearchScope();
  const [limit, setLimit] = useState(8);
  const [added, setAdded] = useState<Set<string>>(new Set());
  const form = useForm<{ query: string }>({ resolver: zodResolver(schema), defaultValues: { query: "" } });

  const submit = form.handleSubmit(({ query }) => {
    setAdded(new Set());
    if (!scope.error && Number.isInteger(limit)) {
      citation?.onSearch();
      search.mutate({ query, ...scope.params, limit });
    }
  });

  const keyOf = (r: PaperRecord) => r.source_id ?? r.doi ?? `${r.provider}:${r.external_id ?? r.title}`;
  const addRecord = (r: PaperRecord) => {
    const { in_library: _ignored, source_id: _id, ...rest } = r;
    add.mutate(rest, {
      onSuccess: () => {
        setAdded((s) => new Set(s).add(keyOf(r)));
        toast.success("Added to library");
      },
    });
  };

  const errorEntries = Object.entries(search.data?.errors ?? {});

  return (
    <div className="space-y-4">
      <form onSubmit={submit} className="space-y-3" role="search" noValidate>
        {citation && <>
          <Button type="button" size="sm" variant="outline" onClick={() => {
            const text = citation.selection().trim();
            if (!text) return toast.info("Select text in the editor first.");
            form.setValue("query", text.slice(0, 300), { shouldValidate: true });
            if (text.length > 300) toast.info("Using the first 300 characters. Review before searching.");
          }}>Use selected text</Button>
          <p className="text-xs text-muted-foreground">Search sends your query to the selected providers unless you choose project sources only. Citations go at the cursor or after the selection captured when you search.</p>
        </>}
        <div className="flex gap-2">
          <div className="flex-1">
            <Input aria-label="Search scholarly literature" placeholder="Search papers, e.g. “contrastive learning medical imaging”" {...form.register("query")} aria-invalid={!!form.formState.errors.query} />
            {form.formState.errors.query && <p role="alert" className="mt-1 text-xs text-destructive">{form.formState.errors.query.message}</p>}
          </div>
          <Button type="submit" loading={search.isPending} disabled={citation?.pending || !!scope.error || !Number.isInteger(limit)}><Search /> Search</Button>
        </div>
        <SearchScope scope={scope} />
          <label className="flex items-center gap-2 text-sm text-muted-foreground">
            {scope.library ? "Library results" : "Per provider"}
            <Input type="number" min={1} max={25} value={limit} onChange={(e) => setLimit(Math.max(1, Math.min(25, +e.target.value || 1)))} className="h-8 w-16" />
          </label>
      </form>
      {search.data && search.variables && (
        <p className="text-sm">Results for “{search.variables.query}” · {search.variables.library_only ? "Project library" : search.variables.providers?.join(", ")} · {search.variables.year_from ?? "Any"}–{search.variables.year_to ?? "Any"}</p>
      )}
      {!!search.data?.undated.length && (
        <details className="text-sm">
          <summary>Excluded: publication year unknown ({search.data.undated.length})</summary>
          <ul>{search.data.undated.map((r) => <li key={keyOf(r)}>{r.title} · {r.provider}</li>)}</ul>
        </details>
      )}

      {errorEntries.length > 0 && (
        <div role="status" className="flex items-start gap-2 rounded-md border border-warning/40 bg-warning/10 p-3 text-xs">
          <AlertTriangle className="h-4 w-4 shrink-0 text-warning" />
          <div>Some providers failed: {errorEntries.map(([k, v]) => `${k}: ${String(v)}`).join("; ")}</div>
        </div>
      )}

      {search.isPending && <div className="space-y-2">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-24" />)}</div>}
      {search.data && search.data.records.length === 0 && <EmptyState icon={Search} title="No matching results" description="Check your search terms, year range and source selection." />}
      {search.data && search.data.records.length > 0 && (
        <ul className="space-y-2" aria-label="Search results">
          {search.data.records.map((r) => {
            const inLib = r.in_library || added.has(keyOf(r));
            return (
              <li key={keyOf(r)} className="rounded-lg border bg-card p-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0 space-y-1">
                    <p className="font-medium leading-snug">{r.title}</p>
                    <p className="text-xs text-muted-foreground">
                      {authorLine(r.authors)} · {r.year ?? "n.d."}{r.venue ? ` · ${r.venue}` : ""}
                      {r.citation_count != null ? ` · ${r.citation_count} citations` : ""}
                    </p>
                    {citation ? <details className="text-sm text-muted-foreground">
                      <summary>Abstract</summary>{r.abstract || "No abstract available."}
                    </details> : r.abstract && <p className="line-clamp-2 text-sm text-muted-foreground">{r.abstract}</p>}
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="outline">{r.provider}</Badge>
                      <ExternalLinks doi={r.doi} url={r.url} pdfUrl={r.pdf_url} />
                    </div>
                  </div>
                  {citation ? <Button size="sm" disabled={!canEdit || citation.pending}
                    onClick={() => citation.onCite(r)}>{inLib ? "Cite" : "Add & cite"}</Button> : <Button
                    size="sm"
                    variant={inLib ? "secondary" : "outline"}
                    disabled={inLib || !canEdit || add.isPending}
                    onClick={() => addRecord(r)}
                    aria-label={inLib ? "Already in library" : `Add “${r.title}” to library`}
                  >
                    {inLib ? <><Check /> In library</> : <><Plus /> Add</>}
                  </Button>}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
