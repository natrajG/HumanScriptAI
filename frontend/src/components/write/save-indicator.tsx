"use client";
import { AlertTriangle, Check, CloudOff, Loader2, PenLine } from "lucide-react";
import type { SaveStatus } from "./use-section-editor";
import { cn } from "@/lib/utils";

export function SaveIndicator({ status, lastSavedAt }: { status: SaveStatus; lastSavedAt: Date | null }) {
  const map = {
    saved: { icon: Check, text: lastSavedAt ? `Saved ${lastSavedAt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : "All changes saved", cls: "text-muted-foreground" },
    dirty: { icon: PenLine, text: "Unsaved changes", cls: "text-muted-foreground" },
    saving: { icon: Loader2, text: "Saving…", cls: "text-muted-foreground" },
    error: { icon: CloudOff, text: "Save failed — will retry on next edit", cls: "text-destructive" },
    conflict: { icon: AlertTriangle, text: "Edit conflict", cls: "text-warning" },
  } as const;
  const { icon: Icon, text, cls } = map[status];
  return (
    <span role="status" aria-live="polite" className={cn("inline-flex items-center gap-1.5 text-xs", cls)}>
      <Icon className={cn("h-3.5 w-3.5", status === "saving" && "animate-spin")} aria-hidden />
      {text}
    </span>
  );
}
