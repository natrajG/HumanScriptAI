"use client";
import Link from "next/link";
import { Check, Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";

export type StepState = "done" | "active" | "running" | "todo";
export interface WorkflowStep { key: string; label: string; detail: string; state: StepState; href?: string }

export function WorkflowStepper({ steps }: { steps: WorkflowStep[] }) {
  return (
    <ol className="grid gap-2 sm:grid-cols-4 lg:grid-cols-8" aria-label="Paper workflow">
      {steps.map((s, i) => {
        const inner = (
          <div
            className={cn(
              "flex h-full flex-col gap-1.5 rounded-lg border p-3 transition-colors",
              s.state === "done" && "border-success/40 bg-success/5",
              s.state === "active" && "border-primary bg-primary/5",
              s.state === "running" && "border-warning/50 bg-warning/5",
              s.href && "hover:border-primary/60",
            )}
          >
            <div className="flex items-center gap-2">
              <span
                className={cn(
                  "grid h-6 w-6 shrink-0 place-items-center rounded-full text-xs font-semibold",
                  s.state === "done" ? "bg-success text-success-foreground" : s.state === "active" ? "bg-primary text-primary-foreground" : "bg-secondary text-muted-foreground",
                )}
                aria-hidden
              >
                {s.state === "done" ? <Check className="h-3.5 w-3.5" /> : s.state === "running" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : i + 1}
              </span>
              <span className="text-sm font-medium">{s.label}</span>
            </div>
            <p className="text-xs text-muted-foreground">{s.detail}</p>
            <span className="sr-only">Status: {s.state}</span>
          </div>
        );
        return (
          <li key={s.key}>
            {s.href ? (
              <Link href={s.href} className="block h-full rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">{inner}</Link>
            ) : inner}
          </li>
        );
      })}
    </ol>
  );
}

