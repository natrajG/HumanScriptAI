"use client";
import { useState } from "react";
import { ChevronDown, ChevronRight, ClipboardList } from "lucide-react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useSectionMutations } from "@/lib/api/projects";
import type { SectionOut } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Field } from "@/components/common/field";

const briefSchema = z.object({
  guidance: z.string().max(10000),
  author_notes: z.string().max(20000),
});
type BriefValues = z.infer<typeof briefSchema>;

/** Outline guidance + authoritative author notes (facts/results) that ground AI drafting. */
export function SectionBrief({ section, canEdit }: { section: SectionOut; canEdit: boolean }) {
  const [open, setOpen] = useState(!section.content_text.trim());
  const { update } = useSectionMutations(section.project_id);
  const form = useForm<BriefValues>({
    resolver: zodResolver(briefSchema),
    values: { guidance: section.guidance ?? "", author_notes: section.author_notes ?? "" },
    resetOptions: { keepDirtyValues: true },
  });
  return (
    <div className="rounded-lg border bg-muted/30">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        {open ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
        <ClipboardList className="h-4 w-4 text-muted-foreground" />
        Section brief
        {!open && section.guidance && <span className="truncate text-xs font-normal text-muted-foreground">— {section.guidance}</span>}
      </button>
      {open && (
        <form
          className="space-y-3 px-3 pb-3"
          onSubmit={form.handleSubmit((v) =>
            update.mutate(
              { sectionId: section.id, body: { guidance: v.guidance || null, author_notes: v.author_notes || null } },
              { onSuccess: () => form.reset(v) },
            ),
          )}
        >
          <Field id="brief-guidance" label="Outline guidance" hint="Key points this section should cover (from the outline).">
            <Textarea rows={3} disabled={!canEdit} {...form.register("guidance")} />
          </Field>
          <Field id="brief-notes"
            label="Author notes, facts & results"
            hint="Authoritative input for the assistant: real numbers, datasets, findings. The AI inserts [AUTHOR INPUT NEEDED] instead of inventing them."
          >
            <Textarea rows={4} disabled={!canEdit} {...form.register("author_notes")} />
          </Field>
          {canEdit && (
            <Button type="submit" size="sm" variant="outline" loading={update.isPending} disabled={!form.formState.isDirty}>
              Save brief
            </Button>
          )}
        </form>
      )}
    </div>
  );
}
