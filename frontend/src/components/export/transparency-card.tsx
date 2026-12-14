"use client";
import { Copy, Cpu, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { useTransparency } from "@/lib/api/output";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ErrorState } from "@/components/common/empty-state";
import { formatNumber, formatUsd, humanize } from "@/lib/utils";

const ORIGIN_VARIANT: Record<string, "secondary" | "accent" | "warning" | "muted"> = {
  author: "secondary",
  ai_drafted: "accent",
  ai_edited: "accent",
  mixed: "warning",
};

function Counts({ title, data }: { title: string; data: Record<string, number> }) {
  const entries = Object.entries(data);
  return (
    <div>
      <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{title}</h4>
      {entries.length === 0 ? (
        <p className="text-sm text-muted-foreground">None</p>
      ) : (
        <div className="flex flex-wrap gap-1.5">
          {entries.map(([k, v]) => <Badge key={k} variant="outline">{humanize(k)}: {v}</Badge>)}
        </div>
      )}
    </div>
  );
}

export function TransparencyCard({ projectId }: { projectId: string }) {
  const { data, isLoading, error, refetch } = useTransparency(projectId);
  const copy = async () => {
    if (!data) return;
    try {
      await navigator.clipboard.writeText(data.suggested_disclosure);
      toast.success("Disclosure text copied");
    } catch {
      toast.error("Could not access the clipboard");
    }
  };
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base"><ShieldCheck className="h-4 w-4 text-primary" /> AI transparency report</CardTitle>
        <CardDescription>Every AI suggestion and your decision on it is logged. Use this to write an accurate AI-use disclosure.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-6">
        {isLoading ? (
          <div className="space-y-2"><Skeleton className="h-20" /><Skeleton className="h-32" /></div>
        ) : error ? (
          <ErrorState error={error} onRetry={() => refetch()} />
        ) : data ? (
          <>
            <div className="rounded-lg border bg-muted/30 p-4">
              <div className="mb-2 flex items-center justify-between gap-2">
                <h3 className="text-sm font-semibold">Suggested disclosure</h3>
                <Button size="sm" variant="outline" onClick={copy}><Copy className="mr-1.5 h-3.5 w-3.5" /> Copy</Button>
              </div>
              <p className="whitespace-pre-wrap font-serif text-sm" data-testid="disclosure-text">{data.suggested_disclosure}</p>
              <p className="mt-3 text-xs text-muted-foreground">
                <span className="font-medium">Venue policy ({data.venue_policy.template}):</span> {data.venue_policy.requirement}
              </p>
            </div>

            <div className="grid gap-4 sm:grid-cols-3">
              <div className="rounded-lg border p-3">
                <p className="text-xs text-muted-foreground">Local-model share</p>
                <p className="text-2xl font-semibold tabular-nums">{data.local_share == null ? "—" : `${Math.round(data.local_share * 100)}%`}</p>
              </div>
              <div className="rounded-lg border p-3 sm:col-span-2">
                <p className="mb-1 flex items-center gap-1 text-xs text-muted-foreground"><Cpu className="h-3.5 w-3.5" /> Models used</p>
                <div className="flex flex-wrap gap-1.5">
                  {data.models.length ? data.models.map((m) => <Badge key={m} variant="secondary">{m}</Badge>) : <span className="text-sm text-muted-foreground">None yet</span>}
                </div>
              </div>
            </div>

            <div>
              <h3 className="mb-2 text-sm font-semibold">Per-section origin & decisions</h3>
              <div className="overflow-x-auto rounded-md border">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Section</TableHead>
                      <TableHead>Origin</TableHead>
                      <TableHead className="text-right">AI suggestions</TableHead>
                      <TableHead className="text-right">Accepted</TableHead>
                      <TableHead className="text-right">Modified</TableHead>
                      <TableHead className="text-right">Rejected</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.sections.map((s) => (
                      <TableRow key={s.section_id}>
                        <TableCell className="font-medium">{s.title}</TableCell>
                        <TableCell><Badge variant={ORIGIN_VARIANT[s.origin] ?? "muted"}>{humanize(s.origin)}</Badge></TableCell>
                        <TableCell className="text-right tabular-nums">{s.ai_suggestions}</TableCell>
                        <TableCell className="text-right tabular-nums">{s.accepted}</TableCell>
                        <TableCell className="text-right tabular-nums">{s.modified}</TableCell>
                        <TableCell className="text-right tabular-nums">{s.rejected}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </div>

            <div>
              <h3 className="mb-2 text-sm font-semibold">Agents</h3>
              {Object.keys(data.agents).length === 0 ? (
                <p className="text-sm text-muted-foreground">No AI agent calls recorded.</p>
              ) : (
                <div className="overflow-x-auto rounded-md border">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Agent</TableHead>
                        <TableHead className="text-right">Calls</TableHead>
                        <TableHead className="text-right">Tokens</TableHead>
                        <TableHead className="text-right">Cost</TableHead>
                        <TableHead className="text-right">Errors</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {Object.entries(data.agents).map(([name, a]) => (
                        <TableRow key={name}>
                          <TableCell>{humanize(name)}</TableCell>
                          <TableCell className="text-right tabular-nums">{a.calls}</TableCell>
                          <TableCell className="text-right tabular-nums">{formatNumber(a.tokens)}</TableCell>
                          <TableCell className="text-right tabular-nums">{formatUsd(a.cost_usd)}</TableCell>
                          <TableCell className="text-right tabular-nums">{a.errors}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <Counts title="References by verification" data={data.references} />
              <Counts title="Evidence claims by status" data={data.evidence_claims} />
            </div>
          </>
        ) : null}
      </CardContent>
    </Card>
  );
}
