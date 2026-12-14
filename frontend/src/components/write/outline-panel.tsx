"use client";
import { useState } from "react";
import { ArrowDown, ArrowUp, MoreHorizontal, Pencil, Plus, Trash2 } from "lucide-react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useSectionMutations } from "@/lib/api/projects";
import type { SectionOut } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { ScrollArea } from "@/components/ui/scroll-area";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/common/field";
import { ConfirmDialog } from "@/components/common/confirm-dialog";
import { StatusDot } from "@/components/common/status-dot";
import { cn, countWords } from "@/lib/utils";

const sectionFormSchema = z.object({
  title: z.string().trim().min(1, "Title is required").max(300),
  word_target: z.string().trim().regex(/^\d*$/, "Whole number").refine((v) => !v || (+v >= 0 && +v <= 50000), "0–50000"),
});
type SectionFormValues = z.infer<typeof sectionFormSchema>;

function SectionDialog({
  open, onOpenChange, initial, title, onSubmit, loading,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  initial?: SectionFormValues;
  title: string;
  loading?: boolean;
  onSubmit: (v: { title: string; word_target: number | null }) => void;
}) {
  const form = useForm<SectionFormValues>({
    resolver: zodResolver(sectionFormSchema),
    values: initial ?? { title: "", word_target: "" },
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>Sections map to the headings of your manuscript.</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={form.handleSubmit((v) => onSubmit({ title: v.title, word_target: v.word_target ? Number(v.word_target) : null }))}
        >
          <Field id="sec-title" label="Title" error={form.formState.errors.title?.message} required>
            <Input autoFocus {...form.register("title")} />
          </Field>
          <Field id="sec-target" label="Target words" hint="Optional" error={form.formState.errors.word_target?.message}>
            <Input inputMode="numeric" {...form.register("word_target")} />
          </Field>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit" loading={loading}>Save</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function OutlinePanel({
  projectId, sections, loading, activeId, onSelect, canEdit,
}: {
  projectId: string;
  sections: SectionOut[] | undefined;
  loading: boolean;
  activeId: string | null;
  onSelect: (id: string) => void;
  canEdit: boolean;
}) {
  const { create, reorder, remove, update } = useSectionMutations(projectId);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<SectionOut | null>(null);
  const [deleting, setDeleting] = useState<SectionOut | null>(null);
  const list = sections ?? [];
  const total = list.reduce((n, s) => n + countWords(s.content_text), 0);

  const move = (idx: number, dir: -1 | 1) => {
    const ids = list.map((s) => s.id);
    const j = idx + dir;
    if (j < 0 || j >= ids.length) return;
    [ids[idx], ids[j]] = [ids[j], ids[idx]];
    reorder.mutate(ids);
  };

  return (
    <aside aria-label="Section outline" className="flex h-full min-h-0 flex-col border-r bg-muted/20">
      <div className="flex items-center justify-between border-b px-3 py-2">
        <div>
          <h2 className="text-sm font-semibold">Outline</h2>
          <p className="text-xs text-muted-foreground">{total.toLocaleString()} words</p>
        </div>
        {canEdit && (
          <Button size="icon-sm" variant="ghost" aria-label="Add section" onClick={() => setAdding(true)}>
            <Plus className="h-4 w-4" />
          </Button>
        )}
      </div>
      <ScrollArea className="min-h-0 flex-1">
        {loading ? (
          <div className="space-y-2 p-3">{Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-10" />)}</div>
        ) : list.length === 0 ? (
          <div className="p-4 text-sm text-muted-foreground">
            No sections yet. Run the outline workflow from the project overview, or add one manually.
          </div>
        ) : (
          <ol className="space-y-0.5 p-2">
            {list.map((s, i) => {
              const words = countWords(s.content_text);
              const pct = s.word_target ? Math.min(100, Math.round((words / s.word_target) * 100)) : null;
              const active = s.id === activeId;
              return (
                <li key={s.id} className="group relative">
                  <button
                    type="button"
                    onClick={() => onSelect(s.id)}
                    aria-current={active ? "true" : undefined}
                    className={cn(
                      "w-full rounded-md px-2.5 py-2 pr-9 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                      active ? "bg-background shadow-sm ring-1 ring-border" : "hover:bg-background/60",
                    )}
                  >
                    <span className="flex items-center gap-2">
                      <StatusDot status={s.status} />
                      <span className="truncate text-sm font-medium">{s.title}</span>
                    </span>
                    <span className="mt-1 flex items-center gap-2 pl-4 text-xs text-muted-foreground">
                      <span className="tabular-nums">{words}{s.word_target ? ` / ${s.word_target}` : ""} words</span>
                      {pct !== null && (
                        <span className="h-1 flex-1 overflow-hidden rounded-full bg-secondary" aria-hidden>
                          <span className="block h-full bg-primary/70" style={{ width: `${pct}%` }} />
                        </span>
                      )}
                    </span>
                  </button>
                  {canEdit && (
                    <DropdownMenu>
                      <DropdownMenuTrigger asChild>
                        <Button
                          size="icon-sm"
                          variant="ghost"
                          className="absolute right-1 top-1.5 opacity-60 group-hover:opacity-100 focus-visible:opacity-100"
                          aria-label={`Actions for ${s.title}`}
                        >
                          <MoreHorizontal className="h-4 w-4" />
                        </Button>
                      </DropdownMenuTrigger>
                      <DropdownMenuContent align="end">
                        <DropdownMenuItem onSelect={() => setEditing(s)}><Pencil className="mr-2 h-4 w-4" />Rename / target</DropdownMenuItem>
                        <DropdownMenuItem disabled={i === 0} onSelect={() => move(i, -1)}><ArrowUp className="mr-2 h-4 w-4" />Move up</DropdownMenuItem>
                        <DropdownMenuItem disabled={i === list.length - 1} onSelect={() => move(i, 1)}><ArrowDown className="mr-2 h-4 w-4" />Move down</DropdownMenuItem>
                        <DropdownMenuSeparator />
                        <DropdownMenuItem destructive onSelect={() => setDeleting(s)}><Trash2 className="mr-2 h-4 w-4" />Delete</DropdownMenuItem>
                      </DropdownMenuContent>
                    </DropdownMenu>
                  )}
                </li>
              );
            })}
          </ol>
        )}
      </ScrollArea>

      <SectionDialog
        open={adding}
        onOpenChange={setAdding}
        title="Add section"
        loading={create.isPending}
        onSubmit={(v) =>
          create.mutate(
            { title: v.title, word_target: v.word_target, position: list.length },
            { onSuccess: (sec) => { setAdding(false); onSelect(sec.id); } },
          )
        }
      />
      <SectionDialog
        open={!!editing}
        onOpenChange={(o) => !o && setEditing(null)}
        title="Edit section"
        initial={editing ? { title: editing.title, word_target: editing.word_target?.toString() ?? "" } : undefined}
        loading={update.isPending}
        onSubmit={(v) =>
          editing && update.mutate({ sectionId: editing.id, body: v }, { onSuccess: () => setEditing(null) })
        }
      />
      <ConfirmDialog
        open={!!deleting}
        onOpenChange={(o) => !o && setDeleting(null)}
        title={`Delete “${deleting?.title ?? ""}”?`}
        description="The section, its content and version history will be removed. This cannot be undone."
        confirmLabel="Delete section"
        destructive
        loading={remove.isPending}
        onConfirm={() => deleting && remove.mutate(deleting.id, { onSuccess: () => setDeleting(null) })}
      />
    </aside>
  );
}
