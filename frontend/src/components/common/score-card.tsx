import { Info } from "lucide-react";
import { cn, humanize, scoreTone } from "@/lib/utils";
import { SimpleTooltip } from "@/components/ui/tooltip";

const TONE_TEXT = {
  good: "text-success",
  fair: "text-warning",
  poor: "text-destructive",
  none: "text-muted-foreground",
} as const;
const TONE_BAR = {
  good: "bg-success",
  fair: "bg-warning",
  poor: "bg-destructive",
  none: "bg-muted-foreground/30",
} as const;

export interface ScoreCardProps {
  label: string;
  score: number | null | undefined;
  criteria?: string;
  previous?: number | null;
  size?: "sm" | "md";
  className?: string;
}

/** Shows a 0–100 score with a tone (good ≥75, fair ≥50, poor <50) and optional criteria tooltip. */
export function ScoreCard({ label, score, criteria, previous, size = "md", className }: ScoreCardProps) {
  const tone = scoreTone(score);
  const value = typeof score === "number" ? Math.round(score) : null;
  const delta = value !== null && typeof previous === "number" ? value - Math.round(previous) : null;
  return (
    <div
      className={cn("rounded-lg border bg-card p-3", className)}
      data-testid="score-card"
      data-tone={tone}
      role="group"
      aria-label={`${label}: ${value === null ? "not available" : `${value} out of 100`}`}
    >
      <div className="flex items-start justify-between gap-2">
        <p className="text-xs font-medium text-muted-foreground">{label}</p>
        {criteria && (
          <SimpleTooltip content={<span className="block max-w-xs">{criteria}</span>}>
            <button type="button" className="text-muted-foreground hover:text-foreground" aria-label={`How ${label} is scored`}>
              <Info className="h-3.5 w-3.5" aria-hidden />
            </button>
          </SimpleTooltip>
        )}
      </div>
      <div className="mt-1 flex items-baseline gap-2">
        <span className={cn("font-semibold tabular-nums", size === "md" ? "text-2xl" : "text-lg", TONE_TEXT[tone])}>
          {value === null ? "—" : value}
        </span>
        {delta !== null && delta !== 0 && (
          <span className={cn("text-xs font-medium", delta > 0 ? "text-success" : "text-destructive")}>
            {delta > 0 ? `+${delta}` : delta}
          </span>
        )}
      </div>
      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-secondary">
        <div className={cn("h-full rounded-full transition-all", TONE_BAR[tone])} style={{ width: `${value ?? 0}%` }} />
      </div>
    </div>
  );
}

export function ScoreGrid({
  scores, criteria, previous, order, exclude = [], size = "sm", className,
}: {
  scores: Record<string, number | null | undefined>;
  criteria?: Record<string, string>;
  previous?: Record<string, number | null | undefined>;
  order?: string[];
  exclude?: string[];
  size?: "sm" | "md";
  className?: string;
}) {
  const keys = (order ?? Object.keys(scores)).filter((k) => k in scores && !exclude.includes(k));
  return (
    <div className={cn("grid grid-cols-2 gap-2", className)}>
      {keys.map((k) => (
        <ScoreCard
          key={k}
          label={humanize(k)}
          score={scores[k]}
          criteria={criteria?.[k]}
          previous={previous?.[k] ?? undefined}
          size={size}
        />
      ))}
    </div>
  );
}
