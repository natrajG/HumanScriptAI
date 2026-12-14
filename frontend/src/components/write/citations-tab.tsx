"use client";
import { useMemo, useState } from "react";
import { ExternalLink, Lightbulb, Plus, Search } from "lucide-react";
import { toast } from "sonner";
import { useReferences } from "@/lib/api/references";
import { useCitationSuggestions } from "@/lib/api/ai";
import type { CitationSuggestion } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { findTextRange } from "@/components/editor/text-convert";
import { doiUrl } from "@/lib/utils";
import { filterReferences, ReferenceRow } from "./citation-picker";
import { useSectionEditorContext } from "./workspace-context";

export function CitationsTab() {
  const ctl = useSectionEditorContext();
  const { editor, section, canEdit } = ctl;
  const refs = useReferences(section.project_id);
  const suggest = useCitationSuggestions(section.project_id);
  const [q, setQ] = useState("");
  const list = useMemo(() => filterReferences(refs.data ?? [], q), [refs.data, q]);

  const insertAtSentence = (s: CitationSuggestion) => {
    if (!editor || !s.cite_key) return;
    const range = findTextRange(editor.state.doc, s.sentence) ?? findTextRange(editor.state.doc, s.sentence.slice(-60));
    if (!range) {
      toast.info("Sentence not found in the editor — place the cursor and insert the citation manually.");
      return;
    }
    const text = editor.state.doc.textBetween(range.from, range.to);
    const end = /[.!?]$/.test(text) ? range.to - 1 : range.to;
    editor.chain().focus().setTextSelection(end).insertContent(" ").insertCitation([s.cite_key]).run();
    toast.success(`Cited ${s.cite_key}`);
  };

  return (
    <div className="space-y-5">
      <section>
        <h3 className="mb-2 text-sm font-semibold">Insert from references</h3>
        <p className="mb-2 text-xs text-muted-foreground">Place the cursor in the editor, then pick a reference.</p>
        <div className="relative mb-2">
          <Search className="absolute left-2 top-2.5 h-4 w-4 text-muted-foreground" aria-hidden />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter references…" className="pl-8" aria-label="Filter references" />
        </div>
        {refs.isLoading ? (
          <div className="space-y-2">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-14" />)}</div>
        ) : list.length === 0 ? (
          <p className="text-sm text-muted-foreground">{refs.data?.length ? "No matches." : "No references in this project yet."}</p>
        ) : (
          <div className="max-h-72 space-y-0.5 overflow-y-auto">
            {list.map((r) => (
              <ReferenceRow key={r.id} r={r} disabled={!canEdit} onInsert={(x) => editor?.chain().focus().insertCitation([x.cite_key]).run()} />
            ))}
          </div>
        )}
      </section>

      <section>
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-sm font-semibold">Citation suggestions</h3>
          <Button size="sm" variant="outline" loading={suggest.isPending} disabled={!section.content_text.trim()} onClick={async () => { await ctl.flush(); suggest.mutate(section.id); }}>
            <Lightbulb className="mr-1.5 h-3.5 w-3.5" /> Find
          </Button>
        </div>
        <p className="mb-2 text-xs text-muted-foreground">
          Finds claims in the saved text that need support and matches them to sources in your library. Only real library
          sources are suggested — review each one before citing.
        </p>
        {suggest.data && (
          suggest.data.suggestions.length === 0 ? (
            <p className="text-sm text-muted-foreground">{suggest.data.note ?? "No suggestions."}</p>
          ) : (
            <ul className="space-y-2">
              {suggest.data.suggestions.map((s, i) => {
                const link = doiUrl(s.doi) ?? s.url ?? null;
                return (
                  <li key={i} className="rounded-md border p-2 text-sm">
                    <p className="border-l-2 pl-2 font-serif italic">{s.sentence}</p>
                    {s.reason && <p className="mt-1 text-xs text-muted-foreground">{s.reason}</p>}
                    {s.source_title ? (
                      <div className="mt-2 text-xs">
                        <span className="font-medium">Suggested source:</span> {s.source_title}
                        {s.support && <p className="mt-1 text-muted-foreground">“{s.support}”</p>}
                        <div className="mt-2 flex items-center gap-2">
                          {s.cite_key && canEdit && (
                            <Button size="sm" variant="outline" onClick={() => insertAtSentence(s)}>
                              <Plus className="mr-1 h-3.5 w-3.5" /> Cite [{s.cite_key}]
                            </Button>
                          )}
                          {link && (
                            <a href={link} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
                              Verify at source <ExternalLink className="h-3 w-3" />
                            </a>
                          )}
                        </div>
                      </div>
                    ) : (
                      <p className="mt-1 text-xs text-warning">No supporting source found in your library — find evidence or soften the claim.</p>
                    )}
                  </li>
                );
              })}
            </ul>
          )
        )}
      </section>
    </div>
  );
}
