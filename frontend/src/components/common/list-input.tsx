"use client";
import { useId, useState } from "react";
import { Plus, X } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";

/** Editable list of strings: "chips" mode for short tags, "list" mode for sentences (objectives, RQs). */
export function ListInput({
  value, onChange, placeholder, mode = "list", max = 30, label, maxLength = 500,
}: {
  value: string[];
  onChange: (v: string[]) => void;
  placeholder?: string;
  mode?: "list" | "chips";
  max?: number;
  label: string;
  maxLength?: number;
}) {
  const [draft, setDraft] = useState("");
  const id = useId();
  const add = () => {
    const items = (mode === "chips" ? draft.split(",") : [draft]).map((s) => s.trim()).filter(Boolean);
    if (!items.length) return;
    onChange([...value, ...items.filter((i) => !value.includes(i))].slice(0, max));
    setDraft("");
  };
  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        <Input
          id={id}
          aria-label={label}
          value={draft}
          maxLength={maxLength}
          placeholder={placeholder}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              add();
            }
          }}
        />
        <Button type="button" variant="outline" size="icon" onClick={add} aria-label={`Add ${label}`} disabled={value.length >= max}>
          <Plus />
        </Button>
      </div>
      {value.length > 0 && (mode === "chips" ? (
        <div className="flex flex-wrap gap-1.5">
          {value.map((v) => (
            <Badge key={v} variant="secondary" className="gap-1 pr-1">
              {v}
              <button type="button" aria-label={`Remove ${v}`} onClick={() => onChange(value.filter((x) => x !== v))} className="rounded-sm hover:bg-foreground/10">
                <X className="h-3 w-3" />
              </button>
            </Badge>
          ))}
        </div>
      ) : (
        <ol className="space-y-1.5">
          {value.map((v, i) => (
            <li key={`${v}-${i}`} className="flex items-start gap-2 rounded-md border bg-card px-3 py-2 text-sm">
              <span className="text-muted-foreground tabular-nums">{i + 1}.</span>
              <span className="flex-1">{v}</span>
              <button type="button" aria-label={`Remove item ${i + 1}`} onClick={() => onChange(value.filter((_, j) => j !== i))} className="text-muted-foreground hover:text-destructive">
                <X className="h-4 w-4" />
              </button>
            </li>
          ))}
        </ol>
      ))}
    </div>
  );
}
