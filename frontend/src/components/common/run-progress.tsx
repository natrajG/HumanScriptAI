"use client";
import { CheckCircle2, Circle, Loader2, XCircle } from "lucide-react";
import { useRun } from "@/lib/api/research";
import type { RunOut } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { cn, humanize, relativeTime } from "@/lib/utils";

/** Polls GET /runs/{id} every 2 s and shows the progress step list until it succeeds or fails. */
export function RunProgress({ runId, onDone, className }: { runId: string; onDone?: (run: RunOut) => void; className?: string }) {
  const { data: run } = useRun(runId, onDone);
  if (!run) {
    return (
      <div className={cn("flex items-center gap-2 text-sm text-muted-foreground", className)}>
        <Loader2 className="h-4 w-4 animate-spin" /> Starting…
      </div>
    );
  }
  const active = run.status === "queued" || run.status === "running";
  return (
    <div className={cn("space-y-2 rounded-lg border bg-card p-3", className)} aria-live="polite">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm font-medium">{humanize(run.workflow)} run</p>
        <RunStatusBadge status={run.status} />
      </div>
      <ol className="space-y-1">
        {run.progress.map((p, i) => {
          const last = i === run.progress.length - 1;
          return (
            <li key={i} className="flex items-start gap-2 text-sm">
              {last && active ? (
                <Loader2 className="mt-0.5 h-3.5 w-3.5 shrink-0 animate-spin text-primary" aria-hidden />
              ) : (
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-success" aria-hidden />
              )}
              <span>
                <span className="font-medium">{humanize(p.step)}</span>
                {p.detail && <span className="text-muted-foreground"> — {p.detail}</span>}
              </span>
            </li>
          );
        })}
        {run.progress.length === 0 && active && (
          <li className="flex items-center gap-2 text-sm text-muted-foreground"><Circle className="h-3.5 w-3.5" /> Waiting for a worker…</li>
        )}
      </ol>
      {run.status === "failed" && (
        <p className="flex items-start gap-2 text-sm text-destructive"><XCircle className="mt-0.5 h-4 w-4 shrink-0" /> {run.error ?? "The run failed."}</p>
      )}
      <p className="text-xs text-muted-foreground">Started {relativeTime(run.created_at)}</p>
    </div>
  );
}

export function RunStatusBadge({ status }: { status: string }) {
  const variant = status === "succeeded" ? "success" : status === "failed" ? "destructive" : status === "running" ? "warning" : "muted";
  return <Badge variant={variant}>{humanize(status)}</Badge>;
}
