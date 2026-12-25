"use client";
import { useMemo, useState } from "react";
import { BookMarked, Search } from "lucide-react";
import { useReferences } from "@/lib/api/references";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { SimpleTooltip } from "@/components/ui/tooltip";
import { VerificationBadge } from "@/components/common/verification-badge";
import type { ReferenceOut } from "@/lib/types";
import { CitationSearch } from "./citation-search";

export function filterReferences(refs: ReferenceOut[], q: string): ReferenceOut[] {
  const s = q.trim().toLowerCase();
  if (!s) return refs;
  return refs.filter((r) =>
    [r.cite_key, r.title, r.authors.join(" "), r.year?.toString() ?? "", r.venue ?? ""].join(" ").toLowerCase().includes(s),
  );
}

export function ReferenceRow({ r, onInsert, disabled }: { r: ReferenceOut; onInsert: (r: ReferenceOut) => void; disabled?: boolean }) {
  return (
    <button
      type="button"
      disabled={disabled}
      onMouseDown={(e) => e.preventDefault()}
      onClick={() => onInsert(r)}
      className="w-full rounded-md px-2 py-2 text-left hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
    >
      <span className="flex items-center justify-between gap-2">
        <code className="truncate text-xs text-primary">{r.cite_key}</code>
        <VerificationBadge status={r.verification_status} problems={r.verification_details?.problems} />
      </span>
      <span className="mt-0.5 line-clamp-2 block text-sm">{r.title}</span>
      <span className="block truncate text-xs text-muted-foreground">
        {r.authors.slice(0, 3).join(", ")}{r.authors.length > 3 ? " et al." : ""}{r.year ? ` · ${r.year}` : ""}
      </span>
    </button>
  );
}

export function CitationPicker({ projectId, onInsert, disabled }: { projectId: string; onInsert: (r: ReferenceOut) => void; disabled?: boolean }) {
  const { data, isLoading } = useReferences(projectId);
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const refs = useMemo(() => filterReferences(data ?? [], q), [data, q]);
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <SimpleTooltip content="Insert citation">
        <PopoverTrigger asChild>
          <button
            type="button"
            disabled={disabled}
            aria-label="Insert citation"
            onMouseDown={(e) => e.preventDefault()}
            className="inline-flex h-8 items-center gap-1 rounded-md px-2 text-sm text-muted-foreground hover:bg-secondary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-40"
          >
            <BookMarked className="h-4 w-4" /> Cite
          </button>
        </PopoverTrigger>
      </SimpleTooltip>
      <PopoverContent className="max-h-[70vh] w-96 max-w-[95vw] overflow-y-auto p-2" align="end"
        onOpenAutoFocus={(e) => e.preventDefault()} onCloseAutoFocus={(e) => e.preventDefault()}>
        <CitationSearch onInserted={() => setOpen(false)} />
        <div className="relative mb-2">
          <Search className="absolute left-2 top-2.5 h-4 w-4 text-muted-foreground" aria-hidden />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search references…" className="pl-8" aria-label="Search references" />
        </div>
        <ScrollArea className="h-72">
          {isLoading ? (
            <p className="p-2 text-sm text-muted-foreground">Loading…</p>
          ) : refs.length === 0 ? (
            <p className="p-2 text-sm text-muted-foreground">
              {data?.length ? "No matching references." : "No references yet. Add them in the Reference Manager or from your literature library."}
            </p>
          ) : (
            refs.map((r) => <ReferenceRow key={r.id} r={r} onInsert={(x) => { onInsert(x); setOpen(false); }} />)
          )}
        </ScrollArea>
      </PopoverContent>
    </Popover>
  );
}
