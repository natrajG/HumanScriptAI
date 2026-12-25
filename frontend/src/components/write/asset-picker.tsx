"use client";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { toast } from "sonner";
import type { Editor } from "@tiptap/core";
import { AssetDisplay } from "@/components/editor/asset-node";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { createAsset, useAssets, type AssetInput, type AssetVersion, type Diagram } from "@/lib/api/assets";
import { errorMessage } from "@/lib/api-client";
import { diagramPng } from "./diagram";
import { DiagramDownloads, DiagramEditor, emptyDiagram, SavedDiagramDownloads } from "./diagram-editor";
import { useSectionEditorContext } from "./workspace-context";

const fields = [
  ["caption", "Caption", 500], ["alt", "Alternative text", 1000], ["origin", "Origin or source", 300],
  ["attribution", "Public credit", 500], ["permission", "Permission or license record", 500],
  ["disclosure", "Public disclosure", 500],
] as const;

function TableEditor({ rows, change }: { rows: string[][]; change: (rows: string[][]) => void }) {
  const width = rows[0].length;
  return <div className="space-y-2">
    <p>First row: column headings. Enter your own data.</p>
    <div className="max-h-60 overflow-auto">
      <table><tbody>{rows.map((row, i) => <tr key={i}>{row.map((cell, j) => <td key={j}>
        <Input required={i === 0} maxLength={120} aria-label={`Row ${i + 1}, column ${j + 1}`}
          className={`min-w-28 ${i === 0 ? "font-semibold" : ""}`} value={cell}
          onChange={e => change(rows.map((r, y) => y === i ? r.map((v, x) => x === j ? e.target.value : v) : r))} />
      </td>)}</tr>)}</tbody></table>
    </div>
    <div className="flex flex-wrap gap-1">
      <Button type="button" size="sm" variant="outline" disabled={rows.length >= 40}
        onClick={() => change([...rows, Array<string>(width).fill("")])}>Add row</Button>
      <Button type="button" size="sm" variant="outline" disabled={width >= 6}
        onClick={() => change(rows.map(row => [...row, ""]))}>Add column</Button>
      <Button type="button" size="sm" variant="ghost" disabled={rows.length <= 2}
        onClick={() => change(rows.slice(0, -1))}>Remove last row</Button>
      <Button type="button" size="sm" variant="ghost" disabled={width === 1}
        onClick={() => change(rows.map(row => row.slice(0, -1)))}>Remove last column</Button>
    </div>
  </div>;
}

function AssetForm({ project, kind, previous, initialDiagram, done }: {
  initialDiagram?: Diagram;
  project: string; kind: AssetInput["kind"]; previous?: AssetVersion; done: (saved?: AssetVersion) => void;
}) {
  const [rows, setRows] = useState(previous?.rows ?? (kind === "table" ? [["", ""], ["", ""]] : []));
  const [diagram, setDiagram] = useState(previous?.diagram ?? initialDiagram);
  const [verified, setVerified] = useState(false);
  const save = useMutation({
    mutationFn: async (form: FormData) => {
      const file = diagram ? await diagramPng(diagram) : form.get("file");
      const value = (key: string) => String(form.get(key) ?? "").trim();
      return createAsset(project, {
        kind, previous_id: previous?.id, rows, caption: value("caption"), alt: value("alt"), origin: value("origin"),
        attribution: value("attribution"), permission: value("permission"), disclosure: value("disclosure"),
        approved: form.has("approved"), diagram,
      }, file instanceof File && file.size ? file : undefined);
    },
    onSuccess: done,
  });
  return <form onSubmit={e => { e.preventDefault(); save.mutate(new FormData(e.currentTarget)); }}>
    <fieldset className="space-y-3" disabled={save.isPending}>
      <h3 className="font-semibold">{previous ? `Revise ${kind} v${previous.version}` : `New ${kind}`}</h3>
      {diagram ? <>
        {previous && <details><summary>Compare with saved v{previous.version}</summary>
          <AssetDisplay project={project} item={previous} /></details>}
        <DiagramEditor diagram={diagram} change={next => { setDiagram(next); setVerified(false); }} />
      </> : kind === "table" ? <TableEditor rows={rows} change={setRows} /> : <label className="block">
        PNG or JPEG · up to 5 MB and 8 megapixels {previous && "· leave blank to reuse the image"}
        <input className="mt-1 block" name="file" type="file" required={!previous} accept="image/png,image/jpeg" />
      </label>}
      {fields.map(([key, label, limit]) => {
        const required = key === "caption" || key === "alt" || key === "origin";
        return <label key={key} className="block">{label}{required && " *"}
          <Input name={key} maxLength={limit} required={required} defaultValue={previous?.[key]} />
        </label>;
      })}
      <label className="flex items-center gap-2"><input type="checkbox" name="approved" required={!!diagram}
        disabled={!!diagram && (!diagram.steps.length || diagram.steps.some(s => !s.label.trim()))}
        checked={verified} onChange={e => setVerified(e.target.checked)} />
        {diagram ? "I verified the labels and relationships and approve this illustration." :
          "I verified the content and approve this version for use."}</label>
      {diagram && verified && <div className="flex gap-2"><DiagramDownloads diagram={diagram} /></div>}
      <p>Saving adds a library version. Insert or apply it separately to change the manuscript.</p>
      {save.error && <p role="alert">{errorMessage(save.error)}</p>}
      <Button loading={save.isPending} disabled={!!diagram && !verified}>Save version</Button>
      <Button variant="ghost" type="button" onClick={() => done()}>Cancel</Button>
    </fieldset>
  </form>;
}

export function placeAsset(editor: Editor, item: AssetVersion, versions: AssetVersion[], inline: boolean) {
  const at = editor.state.selection.to;
  if (inline) return editor.chain().focus().insertContentAt(at, {
    type: "assetRef", attrs: { id: item.asset_id },
  }).run();
  const siblings = new Set(versions.filter(v => v.asset_id === item.asset_id).map(v => v.id));
  let existing: number | undefined;
  editor.state.doc.descendants((node, pos) => {
    if (node.type.name === "assetBlock" && siblings.has(node.attrs.id)) existing = pos;
  });
  const target = existing === undefined ? at : { from: existing, to: existing + 1 };
  return editor.chain().focus().insertContentAt(target, { type: "assetBlock", attrs: { id: item.id } }).run();
}

export function AssetPicker() {
  const { editor, section, canEdit, status } = useSectionEditorContext();
  const [open, setOpen] = useState(false);
  const [expanded, setExpanded] = useState<string>();
  const [edit, setEdit] = useState<{ kind: AssetInput["kind"]; previous?: AssetVersion; initialDiagram?: Diagram }>();
  const query = useAssets(section.project_id, open);
  const versions = query.data ?? [];
  const allowed = canEdit && !!editor && status !== "conflict";
  const canPlace = allowed && !["abstract", "keywords", "references", "thesis_figures", "thesis_tables",
    "thesis_supplements"].includes(section.key);
  function insert(item: AssetVersion, inline: boolean) {
    if (!editor || !allowed || !placeAsset(editor, item, versions, inline)) {
      toast.error("Select an editable paragraph and try again.");
      return;
    }
    setOpen(false);
  }
  return <Dialog open={open} onOpenChange={value => { setOpen(value); setEdit(undefined); setExpanded(undefined); }}>
    <DialogTrigger asChild>
      <Button variant="ghost" size="sm" onMouseDown={e => e.preventDefault()}>Figures &amp; tables</Button>
    </DialogTrigger>
    <DialogContent className="max-w-2xl text-sm">
      <DialogHeader>
        <DialogTitle>Figures and tables</DialogTitle>
        <DialogDescription>Each item has one placement. Insert cross-references anywhere in the text.
          Numbers follow saved manuscript order.</DialogDescription>
      </DialogHeader>
      {edit && allowed ? <AssetForm project={section.project_id} {...edit} done={saved => {
        setEdit(undefined);
        if (saved) {
          setExpanded(saved.id);
          void query.refetch();
          toast.success(`Saved v${saved.version} in the project library.`);
        }
      }} /> : <>
        {allowed && <div className="flex flex-wrap gap-2">
          <Button onClick={() => setEdit({ kind: "figure" })}>Upload figure</Button>
          <Button variant="outline" onClick={() => setEdit({ kind: "figure", initialDiagram: emptyDiagram })}>
            Create diagram</Button>
          <Button variant="outline" onClick={() => setEdit({ kind: "table" })}>Create table</Button>
        </div>}
        {query.error && <p role="alert">{errorMessage(query.error)}</p>}
        {query.isFetching && <p>Loading versions…</p>}
        {!query.isLoading && !query.error && !versions.length && <p>No project figures or tables yet.</p>}
        {versions.map(item => {
          const group = versions.filter(v => v.asset_id === item.asset_id);
          const placed = group.find(v => v.section_id);
          const latest = !group.some(v => v.version > item.version);
          return <div key={item.id} className="rounded border p-3">
            <button className="w-full text-left font-medium" aria-expanded={expanded === item.id}
              onClick={() => setExpanded(expanded === item.id ? undefined : item.id)}>
              {item.label ?? item.kind} · v{item.version}{item.section_id && " · placed"} · {item.caption}
            </button>
            {expanded === item.id && <>
              <AssetDisplay project={section.project_id} item={item} />
              <p className="my-2 text-xs">Alt text: {item.alt} · Origin: {item.origin} · Permission: {item.permission || "not recorded"}</p>
              <div className="flex flex-wrap gap-2">
                {item.diagram && <SavedDiagramDownloads diagram={item.diagram} project={section.project_id} id={item.id} />}
                {allowed && item.diagram && <Button size="sm" variant="outline"
                  onClick={() => setEdit({ kind: "figure", initialDiagram: item.diagram ?? undefined })}>
                  Reuse diagram</Button>}
                {canPlace && !item.section_id && (!placed || placed.section_id === section.id) &&
                  <Button size="sm" onClick={() => insert(item, false)}>{placed ? "Apply this version" : "Insert here"}</Button>}
                {allowed && item.section_id && <Button size="sm" variant="outline" onClick={() => insert(item, true)}>
                  Insert cross-reference</Button>}
                {allowed && latest && <Button size="sm" variant="outline"
                  onClick={() => setEdit({ kind: item.kind, previous: item })}>Edit as new version</Button>}
              </div>
            </>}
          </div>;
        })}
      </>}
    </DialogContent>
  </Dialog>;
}
