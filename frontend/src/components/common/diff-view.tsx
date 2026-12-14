import type { DiffOp } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Word-level diff: insertions in green, deletions in red strike-through, equal text unchanged. */
export function DiffView({ diff, className }: { diff: DiffOp[]; className?: string }) {
  const inserted = diff.filter((d) => d.op === "insert").length;
  const deleted = diff.filter((d) => d.op === "delete").length;
  return (
    <div className={cn("space-y-2", className)}>
      <p className="text-xs text-muted-foreground" aria-live="polite">
        <span className="text-success">{inserted} insertion{inserted === 1 ? "" : "s"}</span>
        {" · "}
        <span className="text-destructive">{deleted} deletion{deleted === 1 ? "" : "s"}</span>
      </p>
      <div className="whitespace-pre-wrap rounded-md border bg-card p-3 font-serif text-[15px] leading-relaxed" data-testid="diff-view">
        {diff.map((d, i) => {
          if (d.op === "insert")
            return <ins key={i} className="rounded-sm bg-success/15 text-success no-underline decoration-success/50">{d.text}</ins>;
          if (d.op === "delete")
            return <del key={i} className="rounded-sm bg-destructive/10 text-destructive line-through">{d.text}</del>;
          return <span key={i}>{d.text}</span>;
        })}
      </div>
    </div>
  );
}
