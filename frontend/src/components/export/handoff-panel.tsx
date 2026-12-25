"use client";
import Link from "next/link";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useProjectPermissions } from "@/hooks/use-can-edit";
import { outputApi } from "@/lib/api/output";
import { useComments, useCommentMutations } from "@/lib/api/projects";
import { errorMessage } from "@/lib/api-client";
import type { HandoffDecision, HandoffItem, PackageOptions, PackagePreview } from "@/lib/types";
import { MarkdownPreview } from "./markdown-preview";

const items: Record<HandoffItem, string> = {
  authorship: "Authorship and contributions", permissions: "Permissions",
  ethics_approval: "Ethics approval", data_availability: "Data availability",
  funding: "Funding", conflicts: "Conflicts of interest", ai_use: "AI-use disclosure",
};
const selectClass = "rounded-md border bg-background px-2 py-1";

function Preview({ data }: { data: PackagePreview }) {
  const c = data.checklist;
  const counts = (values: Record<string, number>) =>
    Object.entries(values).map(([key, value]) => `${key}: ${value}`).join(" · ");
  return <div className="space-y-2 rounded-md border p-3">
    <h4 className="font-semibold">Saved revision {c.revision.slice(0, 12)}</h4>
    <p>Empty sections: {c.sections.filter(s => s.empty).length} · Broken citations: {c.broken_citations}
      {" "}· Open comments: {c.open_feedback}</p>
    <p>{counts(c.issues_by_category) || "No checklist issues flagged."}</p>
    <p>Requirements: {counts(c.requirements) || "none recorded"}</p>
    <p>Coverage: {c.coverage}{c.coverage_stale && " (outdated)"} · Skipped or outdated sections: {c.skipped_or_outdated_sections}</p>
    <p>Scientific review: {c.scientific_review}{c.scientific_review_stale && " (outdated)"}</p>
    {data.author_emails.length > 0 && <p>Author emails available to this format: {data.author_emails.join(", ")}</p>}
    {data.warnings.map((w, i) => <p key={i} className="text-warning">{w}</p>)}
    <p>Inspect the downloaded layout and metadata before sharing.</p>
    <details>
      <summary className="cursor-pointer font-medium">{data.manuscript_name} · Markdown preview</summary>
      <article className="prose prose-sm max-h-80 overflow-auto dark:prose-invert">
        <MarkdownPreview content={data.manuscript} />
      </article>
    </details>
    {Object.entries({ ...data.files,
      "checklist.json": JSON.stringify(c, null, 2) }).map(([name, text]) =>
      <details key={name}>
        <summary className="cursor-pointer break-all font-medium">{name}</summary>
        <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-words bg-muted p-2 text-xs">{text}</pre>
      </details>)}
  </div>;
}

async function readSupplements(files: File[]) {
  if (files.length > 5) throw new Error("Choose up to five supplements.");
  return Promise.all(files.map(async file => {
    if (file.size > 250_000 || !/^[a-zA-Z0-9][a-zA-Z0-9 _.-]{0,94}\.(txt|md|csv)$/.test(file.name)) {
      throw new Error("Use .txt, .md or .csv files up to 250 KB with simple filenames.");
    }
    const text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(await file.arrayBuffer());
    if (!text.trim() || text.includes("\0") || text.slice(0, 1024).includes("%PDF-")) {
      throw new Error("Only nonempty UTF-8 text supplements are allowed.");
    }
    return { name: file.name, text };
  }));
}

export function HandoffPanel({ projectId, refresh }: { projectId: string; refresh: () => void }) {
  const { canEdit, canComment } = useProjectPermissions(projectId);
  const comments = useComments(projectId);
  const { update } = useCommentMutations(projectId);
  const open = comments.data?.filter(c => !c.resolved) ?? [];
  const [options, setOptions] = useState<PackageOptions>({
    format: "docx", anonymous: false, decisions: {}, supplements: [],
  });
  const [files, setFiles] = useState<File[]>([]);
  const [confirmed, setConfirmed] = useState(false);
  const preview = useMutation({
    mutationFn: async () => {
      const selection = { ...options, supplements: await readSupplements(files) };
      return { selection, data: await outputApi.previewPackage(projectId, selection) };
    },
  });
  const freeze = useMutation({
    mutationFn: ({ selection, data }: { selection: PackageOptions; data: PackagePreview }) =>
      outputApi.freezePackage(projectId, selection, data.preview_token),
    onSuccess: () => {
      refresh();
      preview.reset();
      setOptions(current => ({ ...current, decisions: {} }));
      setConfirmed(false);
      toast.success("Frozen ZIP saved in Export history.");
    },
    onError: () => { refresh(); setConfirmed(false); },
  });
  function reset() {
    preview.reset();
    freeze.reset();
    setConfirmed(false);
  }
  const busy = preview.isPending || freeze.isPending;
  return <Card id="handoff">
    <CardHeader><CardTitle className="text-base">Revision and submission handoff</CardTitle></CardHeader>
    <CardContent className="space-y-4 text-sm">
      <p>Review feedback in Write → Comments. Use Version history to compare a saved revision with the editor.
        {" "}<Link className="text-primary underline" href={`/projects/${projectId}/review#submission-checklist`}>Inspect checks</Link></p>
      <Button size="sm" variant="outline" disabled={busy} onClick={() => {
        reset(); void comments.refetch(); refresh();
      }}>Refresh feedback and package status</Button>
      {comments.error ? <p role="alert">{errorMessage(comments.error)}</p> : comments.isLoading
        ? <p>Loading feedback…</p> : <details>
          <summary className="cursor-pointer font-medium">Unresolved comments ({open.length})</summary>
          <ul className="max-h-64 divide-y overflow-auto">{open.map(c => <li className="py-2" key={c.id}>
            <p className="whitespace-pre-wrap break-words">{c.author_name ?? "Project member"}: {c.body}</p>
            {c.section_id && <Link className="text-primary underline" href={`/projects/${projectId}/write?section=${c.section_id}`}>Open section</Link>}
            {canComment && <Button variant="link" disabled={busy || update.isPending}
              onClick={() => update.mutate({ id: c.id, body: { resolved: true } }, {
                onSuccess: () => { reset(); refresh(); },
                onError: err => toast.error(errorMessage(err)),
              })}>Resolve</Button>}
          </li>)}</ul>
        </details>}
      {canEdit && <details>
        <summary className="cursor-pointer font-medium">Prepare a new package</summary>
        <fieldset disabled={busy} className="mt-3 space-y-3" onChange={reset}>
          <p>Uses the saved layout. Each ZIP is shared with project members and remains unchanged after edits.
            Private notes, comments and uploaded research documents are not included.</p>
          <label className="flex items-center gap-2">Manuscript
            <select className={selectClass} value={options.format} onChange={e =>
              setOptions({ ...options, format: e.target.value as PackageOptions["format"] })}>
              <option value="docx">Word</option><option value="pdf">PDF</option>
              <option value="latex">LaTeX bundle</option><option value="markdown">Markdown</option>
            </select>
          </label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={options.anonymous}
            onChange={e => setOptions({ ...options, anonymous: e.target.checked })} />Prepare for anonymous review</label>
          <p>Check each applicable statement in your manuscript. These decisions are included in the checklist, not signatures or approvals.</p>
          {(Object.keys(items) as HandoffItem[]).map(key => <label key={key} className="flex flex-wrap items-center justify-between gap-2">
            {items[key]}
            <select className={selectClass} value={options.decisions[key] ?? "pending"} onChange={e =>
              setOptions({ ...options, decisions: { ...options.decisions, [key]: e.target.value as HandoffDecision } })}>
              <option value="pending">Pending</option><option value="reviewed">Reviewed</option>
              <option value="not_applicable">Not applicable</option>
            </select>
          </label>)}
          <label className="block">Optional public supplements (up to five UTF-8 TXT, MD or CSV files, 250 KB each)
            <input type="file" multiple accept=".txt,.md,.csv" className="mt-1 block max-w-full"
              onChange={e => setFiles(Array.from(e.target.files ?? []))} />
          </label>
          <Button variant="outline" loading={preview.isPending} onClick={() => {
            setConfirmed(false); freeze.reset(); preview.mutate();
          }}>Preview package</Button>
        </fieldset>
        {preview.error && <p role="alert">{errorMessage(preview.error)}</p>}
        {preview.data && <div className="mt-3 space-y-3">
          <Preview data={preview.data.data} />
          <label className="flex items-start gap-2"><input type="checkbox" className="mt-1"
            checked={confirmed} disabled={busy} onChange={e => setConfirmed(e.target.checked)} />
            I checked the selected material and identity risks and want to save this package for project members.</label>
          <Button disabled={!confirmed || freeze.isError} loading={freeze.isPending}
            onClick={() => preview.data && freeze.mutate(preview.data)}>Freeze package</Button>
          {freeze.error && <p role="alert">{errorMessage(freeze.error)} Preview again before retrying.</p>}
        </div>}
      </details>}
    </CardContent>
  </Card>;
}
