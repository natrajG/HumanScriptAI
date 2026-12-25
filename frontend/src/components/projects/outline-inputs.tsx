"use client";
import { useState } from "react";
import { useDocuments } from "@/lib/api/research";
import type { JsonObject } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

export function OutlineInputs({ projectId, onStart, loading, disabled }: {
  projectId: string; onStart: (params: JsonObject) => void; loading: boolean; disabled: boolean;
}) {
  const { data = [], isLoading } = useDocuments(projectId);
  const [selected, setSelected] = useState<string[]>([]);
  const [manual, setManual] = useState("");
  const docs = data.filter((d) => d.purpose === "notes" || d.purpose === "guidelines");
  const notes = docs.filter((d) => d.status === "ready" && d.purpose === "notes" && selected.includes(d.id));
  const candidates = docs.flatMap((d) => d.status === "ready" && d.purpose === "guidelines"
    ? (d.outline_data?.candidates ?? []).map((rule) => ({ ...rule, document_id: d.id })) : []);
  const confirmed = candidates.filter((rule) => selected.includes(JSON.stringify(rule)));
  const rules = manual.split("\n").filter((line) => line.trim()).map((line) => {
    const [name, ...value] = line.split(":");
    return { name: name.trim(), value: value.join(":").trim() };
  });
  const values = new Map<string, string>();
  let error = "";
  for (const { name, value } of [...confirmed, ...rules]) {
    const key = name.toLowerCase();
    if (!name || !value || name.length > 60 || value.length > 200) {
      error = "Enter one requirement per line as Name: value (up to 60 and 200 characters).";
      break;
    }
    if (values.has(key) && values.get(key) !== value.toLowerCase()) {
      error = `Conflicting values for ${name}. Choose one or enter a more specific name.`;
      break;
    }
    values.set(key, value.toLowerCase());
  }
  if (notes.length > 5 || confirmed.length > 20 || rules.length > 20) {
    error = "Choose at most five notes, 20 suggestions and 20 manual requirements.";
  }
  const checkbox = (id: string) => (
    <input type="checkbox" checked={selected.includes(id)} onChange={(e) =>
      setSelected(e.target.checked ? [...selected, id] : selected.filter((s) => s !== id))} />
  );
  return (
    <div className="space-y-2">
      <details className="text-xs">
        <summary className="cursor-pointer font-medium">Optional notes and requirements ({notes.length + confirmed.length + rules.length})</summary>
        <fieldset disabled={disabled || loading} className="mt-2 max-h-80 space-y-3 overflow-y-auto">
          <p>Upload files in Literature &gt; Uploads. Selected notes and confirmed values go to the AI planner for this run only. They are not evidence. Export does not enforce these rules.</p>
          {isLoading && <p>Loading files…</p>}
          {docs.map((d) => (
            <div key={d.id} className="space-y-1 break-words rounded border p-2">
              {d.status !== "ready" ? <p>{d.filename}: {d.error || d.status}</p> : <>
                {d.purpose === "notes" ? <label>{checkbox(d.id)} Include {d.filename}</label> : <strong>{d.filename}</strong>}
                {d.outline_data?.warnings.map((warning) => <p key={warning}>{warning}</p>)}
                {candidates.filter((r) => r.document_id === d.id).map((r) => (
                  <label key={JSON.stringify(r)} className="block py-1">
                    {checkbox(JSON.stringify(r))} Confirm {r.name}: {r.value}
                    <span className="block text-muted-foreground">{d.content_type === "application/pdf" && `Page ${r.page}: `}{r.passage}</span>
                  </label>
                ))}
              </>}
            </div>
          ))}
          <label className="block">Manual requirements (one per line)
            <Textarea value={manual} onChange={(e) => setManual(e.target.value)} placeholder="Abstract limit: 300 words" />
          </label>
        </fieldset>
      </details>
      {error && <p role="alert" className="text-xs text-destructive">{error}</p>}
      <Button size="sm" variant="outline" loading={loading} disabled={disabled || !!error}
        onClick={() => onStart({ note_ids: notes.map((d) => d.id), confirmed_rules: confirmed, manual_rules: rules })}>
        Run outline &amp; plan
      </Button>
    </div>
  );
}
