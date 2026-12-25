"use client";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { qk } from "@/lib/api/keys";
import { useSections } from "@/lib/api/projects";
import { researchApi, useDocuments, useSources } from "@/lib/api/research";
import type { ChatMode, SourceMessage, SourceOut, SourceSet } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { ExternalLinks } from "./external-links";
import { EvidencePdf } from "./evidence-pdf";

const modes: { value: ChatMode; name: string }[] = [
  { value: "ask", name: "Ask a question" }, { value: "summary", name: "Summarise" },
  { value: "compare", name: "Compare and contrast" }, { value: "theory", name: "Explain theory" },
  { value: "argument", name: "Map arguments" }, { value: "gaps", name: "Explore gap hypotheses" },
  { value: "introduction", name: "Introduction from selected notes" },
];
const selectStyle = "w-full rounded-md border bg-background p-2 text-sm";

function Answer({ message, projectId, sources, pdfs }: {
  message: SourceMessage; projectId: string; sources: SourceOut[]; pdfs: Set<string>;
}) {
  return (
    <div className="space-y-2 text-sm">
      <p className="font-semibold">{message.question}</p>
      {!message.claims.length && <p role="status">Insufficient evidence in the selected sources. Try a more specific question or start a new conversation.</p>}
      {message.claims.map(({ text, evidence: e }, i) => {
        const source = sources.find((s) => s.id === e.source_id);
        return (
          <div key={i}>
            <p>{text}</p>
            <details className="mt-1 text-xs">
              <summary className="cursor-pointer text-primary">
                {e.title} · {e.index === null ? "Abstract" : `Passage ${e.index + 1}`}{e.page && ` · p. ${e.page}`}
              </summary>
              <blockquote className="my-2 border-l-2 pl-3">{e.text}</blockquote>
              {!source?.included && <p className="text-warning">Source excluded or unavailable.</p>}
              {source && <ExternalLinks doi={source.doi} url={source.url} pdfUrl={source.pdf_url} />}
              {e.document_id && (pdfs.has(e.document_id)
                ? <EvidencePdf projectId={projectId} documentId={e.document_id} page={e.page} />
                : <p>Saved passage from an upload. See Library for available material.</p>)}
            </details>
          </div>
        );
      })}
    </div>
  );
}

function toggle(ids: string[], id: string) {
  return ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id];
}

export function SourceNotebook({ projectId, canEdit, initialSelection = [] }: {
  projectId: string; canEdit: boolean; initialSelection?: string[];
}) {
  const qc = useQueryClient();
  const sources = useSources(projectId);
  const docs = useDocuments(projectId);
  const sections = useSections(canEdit ? projectId : undefined);
  const key = qk.projects.notebook(projectId);
  const book = useQuery({ queryKey: key, queryFn: () => researchApi.notebook(projectId) });
  const [chosen, setChosen] = useState(initialSelection);
  const [name, setName] = useState("");
  const [threadId, setThread] = useState("");
  const [question, setQuestion] = useState("");
  const [mode, setMode] = useState<ChatMode>("ask");
  const [noteIds, setNoteIds] = useState<string[]>([]);
  const [section, setSection] = useState("");
  const sets = book.data?.sets ?? [];
  const thread = sets.find((s) => s.id === threadId && s.kind === "thread");
  const notes = book.data?.notes ?? [];
  const available = sources.data?.filter((s) => s.included) ?? [];
  const valid = (ids: string[]) => ids.length > 0 && ids.every((id) => available.some((s) => s.id === id));
  const pdfs = new Set(docs.data?.filter((d) => d.purpose === "evidence" && d.status === "ready" &&
    d.content_type === "application/pdf").map((d) => d.id));
  const messages = useQuery({
    queryKey: qk.projects.thread(projectId, threadId), enabled: !!thread,
    queryFn: () => researchApi.thread(projectId, threadId),
  });
  function switchThread(id: string) {
    setThread(id); setQuestion(""); setMode("ask"); setNoteIds([]);
  }
  const create = useMutation({
    mutationFn: (kind: SourceSet["kind"]) => researchApi.createSet(projectId, {
      name: name.trim(), kind, source_ids: chosen,
    }),
    onSuccess: async (saved) => {
      await qc.invalidateQueries({ queryKey: key });
      if (saved.kind === "thread") switchThread(saved.id);
      else toast.success("Source collection saved");
    },
  });
  const ask = useMutation({
    mutationFn: () => researchApi.ask(projectId, threadId, {
      mode, question: question.trim(), note_ids: mode === "introduction" ? noteIds : [],
    }),
    onSuccess: async (reply) => {
      setQuestion("");
      await qc.invalidateQueries({ queryKey: qk.projects.thread(projectId, reply.thread_id) });
    },
  });
  const save = useMutation({
    mutationFn: (id: string) => researchApi.saveNote(projectId, id),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
  });
  const send = useMutation({
    mutationFn: () => researchApi.appendBrief(projectId, section, noteIds),
    onSuccess: async () => {
      await Promise.all([qc.invalidateQueries({ queryKey: qk.projects.sections(projectId) }),
        qc.invalidateQueries({ queryKey: qk.section(section) })]);
      setNoteIds([]);
      toast.success("Notes appended to the section brief");
    },
  });
  const invalidNotes = mode === "introduction" && (!noteIds.length || noteIds.length > 3 ||
    notes.some((n) => noteIds.includes(n.id) && n.claims.some((c) => !thread?.source_ids.includes(c.evidence.source_id))));
  const busy = ask.isPending || create.isPending || send.isPending;
  const error = book.error ?? sources.error ?? docs.error ?? messages.error ?? sections.error;
  if (error) return <p role="alert">{error.message}</p>;
  if (book.isLoading || sources.isLoading) return <p>Loading notebook…</p>;
  return (
    <div className="space-y-5">
      <p className="text-sm text-muted-foreground">Shared project notebook. Answers use selected excerpts, not a full review. Verify each quotation before relying on it.</p>
      <div className="grid gap-5 lg:grid-cols-[20rem_1fr]">
        {canEdit && <fieldset disabled={busy} className="space-y-3 rounded-lg border p-4">
          <legend className="font-medium">New selection · {chosen.length}/10</legend>
          <select className={selectStyle} aria-label="Load collection" value="" onChange={(e) => {
            const saved = sets.find((s) => s.id === e.target.value);
            if (saved) { setChosen(saved.source_ids); setName(saved.name); }
          }}>
            <option value="">Load collection…</option>
            {sets.filter((s) => s.kind === "collection").map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          {!available.length && <p className="text-sm">Include sources in the Library first.</p>}
          <div className="max-h-64 space-y-2 overflow-y-auto">
            {available.map((s) => <label key={s.id} className="flex items-start gap-2 text-sm">
              <input type="checkbox" checked={chosen.includes(s.id)} disabled={chosen.length >= 10 && !chosen.includes(s.id)}
                onChange={() => setChosen(toggle(chosen, s.id))} />
              {s.title} ({s.year ?? "n.d."})
            </label>)}
          </div>
          {!!chosen.length && !valid(chosen) && <p role="alert">Collection contains unavailable sources. Clear and reselect.</p>}
          <Button size="sm" variant="ghost" onClick={() => setChosen([])}>Clear selection</Button>
          <Input aria-label="Collection or conversation name" placeholder="Name this selection" maxLength={150}
            value={name} onChange={(e) => setName(e.target.value)} />
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" disabled={!valid(chosen) || !name.trim()} onClick={() => create.mutate("collection")}>Save collection</Button>
            <Button size="sm" disabled={!valid(chosen) || !name.trim()} onClick={() => create.mutate("thread")}>Start chat</Button>
          </div>
          {create.error && <p role="alert">{create.error.message}</p>}
        </fieldset>}
        <div className="min-w-0 space-y-3">
          <select aria-label="Conversation" className={selectStyle} value={threadId} disabled={busy} onChange={(e) => switchThread(e.target.value)}>
            <option value="">Open a conversation…</option>
            {sets.filter((s) => s.kind === "thread").map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          {thread && <>
            <p className="text-sm">Fixed chat sources: {thread.source_ids.map((id) => available.find((s) => s.id === id)?.title ?? "Unavailable").join("; ")}</p>
            {!valid(thread.source_ids) && <p role="alert">Restore excluded sources or start another chat.</p>}
            {messages.data?.map((m) => <article key={m.id} className="space-y-2 rounded-lg border p-3">
              <Answer message={m} projectId={projectId} sources={sources.data ?? []} pdfs={pdfs} />
              {canEdit && !!m.claims.length && (notes.some((n) => n.id === m.id) ? <p className="text-xs">Saved to notes</p>
                : <Button variant="outline" size="sm" disabled={save.isPending} onClick={() => save.mutate(m.id)}>Save answer to notes</Button>)}
            </article>)}
            {save.error && <p role="alert">{save.error.message}</p>}
            {canEdit && <fieldset disabled={busy || !valid(thread.source_ids)} className="space-y-2">
              <select aria-label="Chat task" className={selectStyle} value={mode} onChange={(e) => {
                const selected = modes.find((m) => m.value === e.target.value);
                if (selected) setMode(selected.value);
              }}>
                {modes.map((m) => <option key={m.value} value={m.value} disabled={m.value === "compare" && thread.source_ids.length < 2}>{m.name}</option>)}
              </select>
              {invalidNotes && <p className="text-sm">Select 1–3 saved notes below citing only this conversation’s sources.</p>}
              <Textarea aria-label="Question" placeholder={mode === "ask" ? "Ask about these sources…" : "Optional focus…"}
                maxLength={1500} value={question} onChange={(e) => setQuestion(e.target.value)} />
              <Button loading={ask.isPending} disabled={invalidNotes || (mode === "ask" && !question.trim())}
                onClick={() => ask.mutate()}>Send</Button>
              {ask.error && <p role="alert">{ask.error.message}</p>}
            </fieldset>}
          </>}
        </div>
      </div>
      <fieldset className="space-y-3" disabled={busy}>
        <legend className="font-semibold">Saved notes ({notes.length})</legend>
        {notes.map((note) => <div key={note.id} className="flex items-start gap-3 rounded-lg border p-3">
          {canEdit && <input type="checkbox" aria-label={`Select note: ${note.question}`} checked={noteIds.includes(note.id)}
            onChange={() => setNoteIds(toggle(noteIds, note.id))} />}
          <Answer message={note} projectId={projectId} sources={sources.data ?? []} pdfs={pdfs} />
        </div>)}
        {canEdit && !!notes.length && <>
          <select className={selectStyle} aria-label="Destination section" value={section} onChange={(e) => setSection(e.target.value)}>
            <option value="">Choose a section brief…</option>
            {sections.data?.map((s) => <option value={s.id} key={s.id}>{s.number} {s.title}</option>)}
          </select>
          <Button disabled={!section || !noteIds.length || noteIds.length > 10} onClick={() => send.mutate()}>
            Append selected notes to brief ({noteIds.length}/10)
          </Button>
          {send.error && <p role="alert">{send.error.message}</p>}
        </>}
      </fieldset>
    </div>
  );
}
