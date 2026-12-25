"use client";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { qk } from "@/lib/api/keys";
import { researchApi, useDocuments } from "@/lib/api/research";
import type { DraftSection } from "@/lib/types";
import { downloadBlob } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog";

export function DraftImportDialog({ projectId, thesis }: { projectId: string; thesis: boolean }) {
  const [open, setOpen] = useState(false);
  const [paste, setPaste] = useState("");
  const [selected, setSelected] = useState("");
  const [sections, setSections] = useState<DraftSection[]>([]);
  const qc = useQueryClient();
  const docs = useDocuments(projectId);
  const drafts = docs.data?.filter((d) => d.purpose === "draft") ?? [];
  const draft = drafts.find((d) => d.id === selected);
  const upload = useMutation({
    mutationFn: (file: File) => researchApi.upload(projectId, file, { purpose: "draft", styleConsent: false }),
    onSuccess: async (doc) => {
      setSelected(doc.id);
      setPaste("");
      await qc.invalidateQueries({ queryKey: qk.projects.documents(projectId) });
    },
  });
  const download = useMutation({
    mutationFn: () => researchApi.draftOriginal(projectId, selected),
    onSuccess: ({ blob }) => downloadBlob(blob, draft?.filename ?? "draft"),
  });
  const preview = useMutation({
    mutationFn: () => researchApi.draftPreview(projectId, selected),
    onSuccess: (result) => setSections(result.sections),
  });
  const save = useMutation({
    mutationFn: () => researchApi.importDraft(projectId, selected, sections),
    onSuccess: async ({ section_ids }) => {
      await qc.invalidateQueries({ queryKey: qk.projects.detail(projectId) });
      await qc.invalidateQueries({ queryKey: qk.projects.list() });
      toast.success(`Added ${section_ids.length} sections. Review them in Write.`);
      setSections([]);
      preview.reset();
      setOpen(false);
    },
  });
  const busy = upload.isPending || preview.isPending || save.isPending || download.isPending;
  const invalid = sections.some((s, i) => !s.title.trim() || s.level > (sections[i - 1]?.level ?? 0) + 1);
  const update = (index: number, change: Partial<DraftSection>) =>
    setSections((all) => all.map((s, i) => i === index ? { ...s, ...change } : s));
  const result = preview.data;
  return (
    <Dialog open={open} onOpenChange={(next) => { if (!busy) setOpen(next); }}>
      <DialogTrigger asChild><Button variant="outline">Import draft</Button></DialogTrigger>
      <DialogContent className="max-w-3xl">
        <DialogHeader>
          <DialogTitle>{result ? "Review draft sections" : "Import an existing draft"}</DialogTitle>
          <DialogDescription>
            Originals are saved in project uploads, never as research evidence. Import adds new sections without
            replacing existing chapters or starter headings.
          </DialogDescription>
        </DialogHeader>
        {!result ? (
          <fieldset disabled={busy} className="space-y-4 text-sm">
            <label className="block">Save a DOCX, TXT or Markdown draft
              <Input type="file" accept=".docx,.txt,.md" onChange={(event) => {
                const file = event.target.files?.[0];
                if (file) upload.mutate(file);
                event.target.value = "";
              }} />
            </label>
            <label className="block">Or paste your manuscript
              <Textarea rows={5} value={paste} onChange={(e) => { setPaste(e.target.value); setSelected(""); }}
                placeholder="Use # Chapter and ## Subsection for heading levels." />
            </label>
            <Button variant="outline" disabled={!paste.trim()} loading={upload.isPending}
              onClick={() => upload.mutate(new File([paste], "Pasted draft.txt", { type: "text/plain" }))}>
              Save pasted draft
            </Button>
            <label className="block">Saved project drafts
              <select className="block w-full rounded border bg-background p-2" value={selected} disabled={!!paste.trim()}
                onChange={(e) => setSelected(e.target.value)}>
                <option value="">Select a draft</option>
                {drafts.map((d) => <option key={d.id} value={d.id}>
                  {d.filename} · {new Date(d.created_at).toLocaleString()} · {d.imported_at ? "Imported" : d.status}
                </option>)}
              </select>
            </label>
            {draft?.error && <p role="alert">{draft.error}</p>}
            {draft?.content_type === "application/pdf" && <p>PDF import is unavailable. Paste the text or use DOCX.</p>}
            {draft && <DialogFooter>
              <Button variant="outline" onClick={() => download.mutate()}>Download original</Button>
              <Button disabled={!!draft.imported_at || draft.status !== "ready" || draft.content_type === "application/pdf"}
                loading={preview.isPending} onClick={() => preview.mutate()}>Preview draft</Button>
            </DialogFooter>}
          </fieldset>
        ) : (
          <fieldset disabled={busy} className="space-y-4 text-sm">
            <p>{draft?.filename} · {sections.length} new sections. Check titles and numbering, especially numbered lists.
              Citations and bibliography entries remain unresolved plain text. Figures are not imported.</p>
            {result.warnings.map((w) => <p className="text-warning" key={w}>{w}</p>)}
            <details>
              <summary className="cursor-pointer">Possible citations ({result.citations.length}) and figures ({result.figures.length}) in original</summary>
              <p className="break-words">{result.citations.join(" · ")}</p>
              {result.figures.map((f, i) => <p key={i}>{f}</p>)}
            </details>
            {sections.map((s, i) => (
              <div key={i} className="space-y-2 rounded border p-3">
                <div className="flex gap-2">
                  <Input aria-label={`Section ${i + 1} title`} value={s.title} maxLength={300}
                    onChange={(e) => update(i, { title: e.target.value })} />
                  {thesis && <select className="rounded border bg-background px-2" aria-label={`Section ${i + 1} level`}
                    value={s.level} onChange={(e) => update(i, { level: Number(e.target.value) })}>
                    {Array.from({ length: 9 }, (_, j) => <option key={j} value={j + 1}>Level {j + 1}</option>)}
                  </select>}
                </div>
                <Textarea aria-label={`Section ${i + 1} text`} rows={4} value={s.text}
                  onChange={(e) => update(i, { text: e.target.value })} />
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="outline" disabled={sections.length >= 500} onClick={() => {
                    const next = [...sections];
                    next.splice(i + 1, 0, { title: "", level: s.level, text: "" });
                    setSections(next);
                  }}>Add section below</Button>
                  {i > 0 && <Button size="sm" variant="outline" onClick={() => {
                    const prev = sections[i - 1];
                    const next = [...sections];
                    next.splice(i - 1, 2, { ...prev, text: [prev.text, s.title, s.text].filter(Boolean).join("\n\n") });
                    setSections(next);
                  }}>Merge into previous</Button>}
                </div>
              </div>
            ))}
            {invalid && <p role="alert">Name each section. Start at level 1 and do not skip heading levels.</p>}
            <DialogFooter>
              <Button variant="outline" onClick={() => { preview.reset(); setSections([]); }}>Discard preview edits</Button>
              <Button disabled={invalid || !draft || !!draft.imported_at} loading={save.isPending}
                onClick={() => save.mutate()}>Import as new sections</Button>
            </DialogFooter>
          </fieldset>
        )}
      </DialogContent>
    </Dialog>
  );
}
