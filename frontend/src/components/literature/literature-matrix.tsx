"use client";
import { Table2 } from "lucide-react";
import type { LiteratureOut } from "@/lib/types";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { SimpleTooltip } from "@/components/ui/tooltip";
import { EmptyState } from "@/components/common/empty-state";
import { authorLine, ExternalLinks } from "./external-links";

const COLS = ["problem", "methodology", "dataset", "findings", "limitations", "relevance"] as const;

export function LiteratureMatrix({ data }: { data: LiteratureOut }) {
  const { matrix, rows } = data;
  if (!rows.length) {
    return <EmptyState icon={Table2} title="No analysed sources yet" description="Run discovery to extract problem, method, data and findings from each included source." />;
  }
  const titleOf = (id: string) => rows.find((r) => r.source_id === id)?.title ?? "source";
  return (
    <div className="space-y-6">
      {((matrix.themes?.length ?? 0) > 0 || (matrix.common_approaches?.length ?? 0) > 0 || (matrix.limitations?.length ?? 0) > 0) && (
        <div className="grid gap-4 lg:grid-cols-3">
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-sm">Themes</CardTitle></CardHeader>
            <CardContent className="space-y-2 text-sm">
              {matrix.themes?.map((t, i) => (
                <div key={i}>
                  <p className="font-medium">{t.name}</p>
                  {t.summary && <p className="text-xs text-muted-foreground">{t.summary}</p>}
                  {!!t.sources?.length && <p className="text-xs text-muted-foreground">{t.sources.length} sources</p>}
                </div>
              )) ?? <p className="text-muted-foreground">—</p>}
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-sm">Common approaches</CardTitle></CardHeader>
            <CardContent className="space-y-1 text-sm">
              {matrix.common_approaches?.map((a, i) => (
                <SimpleTooltip key={i} content={(a.sources ?? []).map(titleOf).join("; ") || "No linked sources"}>
                  <p tabIndex={0}>• {a.approach} <span className="text-xs text-muted-foreground">({a.sources?.length ?? 0})</span></p>
                </SimpleTooltip>
              ))}
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-sm">Recurring limitations</CardTitle></CardHeader>
            <CardContent className="space-y-1 text-sm">
              {matrix.limitations?.map((l, i) => (
                <p key={i}>• {l.limitation} <span className="text-xs text-muted-foreground">({l.sources?.length ?? 0})</span></p>
              ))}
            </CardContent>
          </Card>
        </div>
      )}
      <div className="overflow-x-auto rounded-lg border">
        <Table className="min-w-[1100px]">
          <TableHeader>
            <TableRow>
              <TableHead className="w-64">Source</TableHead>
              {COLS.map((c) => <TableHead key={c} className="capitalize">{c}</TableHead>)}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((r) => (
              <TableRow key={r.source_id} className="align-top">
                <TableCell className="space-y-1">
                  <p className="font-medium leading-snug">{r.title}</p>
                  <p className="text-xs text-muted-foreground">{authorLine(r.authors, 2)} · {r.year ?? "n.d."}</p>
                  {r.analysis_basis && (
                    <SimpleTooltip content="Extracted from the abstract and metadata only — verify against the full text before relying on it.">
                      <Badge variant="warning" tabIndex={0}>from {r.analysis_basis}</Badge>
                    </SimpleTooltip>
                  )}
                  <ExternalLinks doi={r.doi} url={r.url} />
                </TableCell>
                {COLS.map((c) => (
                  <TableCell key={c} className="text-xs leading-relaxed">{r[c] || <span className="text-muted-foreground">—</span>}</TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
