"use client";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { z } from "zod";
import { qk } from "@/lib/api/keys";
import { researchApi, type OutlineApproval } from "@/lib/api/research";
import type { RunOut } from "@/lib/types";
import { humanize } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog";

const node = z.object({ key: z.string(), title: z.string(), generated: z.boolean(), guidance: z.string() });
const proposalSchema = z.object({
  plan: z.record(z.string(), z.union([z.string(), z.array(z.string())])),
  existing: z.array(node.extend({ guidance: z.string().nullable(), append: z.boolean().optional() })),
  additions: z.array(node.extend({ placement: z.string() })),
});

export function OutlineProposal({ run, canEdit }: { run: RunOut; canEdit: boolean }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [titles, setTitles] = useState<Record<string, string>>({});
  const apply = useMutation({
    mutationFn: (changes: OutlineApproval) =>
      researchApi.applyOutline(run.project_id, run.id, changes),
    onSuccess: async () => {
      setOpen(false);
      await Promise.all([
        qc.invalidateQueries({ queryKey: qk.projects.detail(run.project_id) }),
        qc.invalidateQueries({ queryKey: qk.projects.list() }),
        qc.invalidateQueries({ queryKey: qk.run(run.id) }),
      ]);
      toast.success("Selected outline changes applied");
    },
  });
  const parsed = proposalSchema.safeParse(run.result.proposal);
  if (!parsed.success) return <p role="alert">Unable to read this proposal. Generate a new one.</p>;
  const { plan, existing, additions } = parsed.data;
  const changes = {
    plan_fields: Object.keys(plan).filter((key) => selected.includes(`plan:${key}`)),
    guidance_keys: existing.filter((s) => selected.includes(`guide:${s.key}`)).map((s) => s.key),
    additions: Object.fromEntries(additions.filter((s) => selected.includes(`add:${s.key}`))
      .map((s) => [s.key, (titles[s.key] ?? s.title).trim()])),
  };
  const checkbox = (id: string) => (
    <input type="checkbox" checked={selected.includes(id)} onChange={(e) =>
      setSelected(e.target.checked ? [...selected, id] : selected.filter((s) => s !== id))} />
  );
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button id="outline-proposal" size="sm">Review proposal</Button></DialogTrigger>
      <DialogContent className="max-w-3xl">
        <DialogHeader>
          <DialogTitle>Review thesis outline changes</DialogTitle>
          <DialogDescription>
            Only checked changes will be applied. Existing text, notes, citations and populated guidance stay intact.
            Closing without applying leaves your thesis unchanged.
          </DialogDescription>
        </DialogHeader>
        <fieldset disabled={!canEdit || apply.isPending} className="space-y-4 text-sm">
          <p>Title and submission details come from Edit plan. Word generates the contents from headings.
            Figure and table entries come from saved placements. Add list sections for extra text only.
            Enter supplement lists manually.</p>
          {Object.keys(plan).length > 0 && <h3 className="font-semibold">Fill empty plan fields</h3>}
          {Object.entries(plan).map(([key, value]) => (
            <label key={key} className="block">
              {checkbox(`plan:${key}`)} Add {humanize(key)}
              <span className="block whitespace-pre-line pl-5">{Array.isArray(value) ? value.join("\n") : value}</span>
            </label>
          ))}
          <h3 className="font-semibold">Current outline</h3>
          {existing.map((s) => (
            <div key={s.key}>
              {s.guidance ? <>
                <label>{checkbox(`guide:${s.key}`)} {s.append ? "Append linked questions to guidance" : `Add ${s.generated ? "AI" : "starter"} guidance`}: {s.title}</label>
                <p className="whitespace-pre-line pl-5 text-muted-foreground">{s.guidance}</p>
              </> : <p>Keep unchanged: {s.title}</p>}
            </div>
          ))}
          <h3 className="font-semibold">Optional new sections</h3>
          {additions.map((s) => (
            <div key={s.key} className="space-y-1 rounded border p-3">
              <label>{checkbox(`add:${s.key}`)} Add {s.title}</label>
              <p className="text-xs text-muted-foreground">{s.placement} · {s.generated ? "AI suggestion" : "Starter"}</p>
              {selected.includes(`add:${s.key}`) && (
                <Input aria-label={`Title for ${s.title}`} maxLength={300} value={titles[s.key] ?? s.title}
                  onChange={(e) => setTitles({ ...titles, [s.key]: e.target.value })} />
              )}
              <p className="whitespace-pre-line text-muted-foreground">{s.guidance}</p>
            </div>
          ))}
        </fieldset>
        {apply.error && <p role="alert" className="text-sm text-destructive">{apply.error.message}</p>}
        <DialogFooter>
          <Button variant="outline" disabled={apply.isPending} onClick={() => setOpen(false)}>Close without applying</Button>
          {canEdit && <Button loading={apply.isPending} disabled={!selected.length || Object.values(changes.additions).includes("")}
            onClick={() => apply.mutate(changes)}>Apply selected changes ({selected.length})</Button>}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
