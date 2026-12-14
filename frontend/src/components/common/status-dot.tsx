import { cn } from "@/lib/utils";

const COLORS: Record<string, string> = {
  empty: "bg-muted-foreground/30",
  drafting: "bg-warning",
  drafted: "bg-primary",
  approved: "bg-success",
  queued: "bg-muted-foreground/50",
  running: "bg-warning animate-pulse",
  processing: "bg-warning animate-pulse",
  pending: "bg-muted-foreground/50",
  succeeded: "bg-success",
  ready: "bg-success",
  failed: "bg-destructive",
};

export function StatusDot({ status, className }: { status: string; className?: string }) {
  return (
    <span
      role="img"
      aria-label={`Status: ${status}`}
      className={cn("inline-block h-2 w-2 shrink-0 rounded-full", COLORS[status] ?? "bg-muted-foreground/40", className)}
    />
  );
}
