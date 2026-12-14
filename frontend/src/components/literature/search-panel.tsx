"use client";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { AlertTriangle, Check, Plus, Search } from "lucide-react";
import { toast } from "sonner";
import { useSearch, useSourceMutations } from "@/lib/api/research";
import type { PaperRecord, SearchProvider } from "@/lib/types";
import { SEARCH_PROVIDERS } from "@/lib/providers-list";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/common/empty-state";
import { ExternalLinks, authorLine } from "./external-links";

const schema = z.object({ query: z.string().trim().min(3, "At least 3 characters").max(300) });

export function SearchPanel({ projectId, canEdit }: { projectId: string; canEdit: boolean }) {
  const search = useSearch(projectId);
  const { add } = useSourceMutations(projectId);
  const [providers, setProviders] = useState<SearchProvider[]>(["openalex", "crossref", "arxiv"]);
  const [limit, setLimit] = useState(8);
  const [added, setAdded] = useState<Set<string>>(new Set());
  const form = useForm<{ query: string }>({ resolver: zodResolver(schema), defaultValues: { query: "" } });

  const submit = form.handleSubmit(({ query }) => {
    setAdded(new Set());
    search.mutate({ query, providers, limit });
  });

  const keyOf = (r: PaperRecord) => r.doi ?? r.external_id ?? `${r.provider}:${r.title}`;
  const addRecord = (r: PaperRecord) => {
    const { in_library: _ignored, ...rest } = r;
    add.mutate(rest, {
      onSuccess: () => {
        setAdded((s) => new Set(s).add(keyOf(r)));
        toast.success("Added to library");
      },
    });
  };

  const errors = search.data?.errors;
  const errorEntries = errors && !Array.isArray(errors) ? Object.entries(errors) : (errors as string[] | undefined)?.map((e, i) => [String(i), e] as const) ?? [];

  return (
    <div className="space-y-4">
      <form onSubmit={submit} className="space-y-3" role="search" noValidate>
        <div className="flex gap-2">
          <div className="flex-1">
            <Input aria-label="Search scholarly literature" placeholder="Search papers, e.g. “contrastive learning medical imaging”" {...form.register("query")} aria-invalid={!!form.formState.errors.query} />
            {form.formState.errors.query && <p role="alert" className="mt-1 text-xs text-destructive">{form.formState.errors.query.message}</p>}
          </div>
          <Button type="submit" loading={search.isPending} disabled={providers.length === 0}><Search /> Search</Button>
        </div>
        <fieldset className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <legend className="sr-only">Providers</legend>
          {SEARCH_PROVIDERS.map((p) => (
            <label key={p.value} className="flex items-center gap-1.5 text-sm">
              <Checkbox
                checked={providers.includes(p.value)}
                onCheckedChange={(c) => setProviders((prev) => (c ? [...prev, p.value] : prev.filter((x) => x !== p.value)))}
              />
              {p.label}
            </label>
          ))}
          <label className="ml-auto flex items-center gap-2 text-sm text-muted-foreground">
            Per provider
            <Input type="number" min={1} max={25} value={limit} onChange={(e) => setLimit(Math.max(1, Math.min(25, +e.target.value || 1)))} className="h-8 w-16" />
          </label>
        </fieldset>
      </form>

      {errorEntries.length > 0 && (
        <div role="status" className="flex items-start gap-2 rounded-md border border-warning/40 bg-warning/10 p-3 text-xs">
          <AlertTriangle className="h-4 w-4 shrink-0 text-warning" />
          <div>Some providers failed: {errorEntries.map(([k, v]) => `${k}: ${String(v)}`).join("; ")}</div>
        </div>
      )}

      {search.isPending && <div className="space-y-2">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-24" />)}</div>}
      {search.data && search.data.records.length === 0 && <EmptyState icon={Search} title="No results" description="Try broader terms or more providers." />}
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
                    {r.abstract && <p className="line-clamp-2 text-sm text-muted-foreground">{r.abstract}</p>}
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="outline">{r.provider}</Badge>
                      <ExternalLinks doi={r.doi} url={r.url} pdfUrl={r.pdf_url} />
                    </div>
                  </div>
                  <Button
                    size="sm"
                    variant={inLib ? "secondary" : "outline"}
                    disabled={inLib || !canEdit || add.isPending}
                    onClick={() => addRecord(r)}
                    aria-label={inLib ? "Already in library" : `Add “${r.title}” to library`}
                  >
                    {inLib ? <><Check /> In library</> : <><Plus /> Add</>}
                  </Button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
