"use client";
import { useEffect, useRef } from "react";
import type { Editor } from "@tiptap/core";
import { toast } from "sonner";
import { SearchPanel } from "@/components/literature/search-panel";
import { useSourceMutations } from "@/lib/api/research";
import type { PaperRecord } from "@/lib/types";
import { useSectionEditorContext } from "./workspace-context";

export function citationTarget(editor: Editor) {
  const { doc, selection } = editor.state;
  const end = Math.min(selection.to, doc.content.size - 1);
  const text = doc.textBetween(selection.from, end);
  const pos = end - (/[.!?]$/.test(text) ? 1 : 0);
  const needsSpace = /\S/.test(doc.textBetween(pos - 1, pos, "", "X"));
  const trailingSpace = !/[\s.,;:!?)]/.test(doc.textBetween(pos, pos + 1));
  return (key: string) => {
    if (editor.isDestroyed || !editor.isEditable || editor.state.doc !== doc) {
      toast.warning("The draft changed. Place the cursor and insert the saved reference manually.");
      return false;
    }
    const chain = editor.chain().focus().setTextSelection(pos);
    if (needsSpace) chain.insertContent(" ");
    const inserted = chain.insertCitation([key], undefined, trailingSpace).run();
    if (!inserted) toast.error("Could not insert the citation at this position.");
    return inserted;
  };
}

export function CitationSearch({ onInserted }: { onInserted?: () => void }) {
  const { section, editor, canEdit, getSelection, status } = useSectionEditorContext();
  const { add, toReference } = useSourceMutations(section.project_id);
  const target = useRef<ReturnType<typeof citationTarget> | null>(null);
  useEffect(() => () => { target.current = null; }, [editor]);
  const cite = ({ source_id, in_library: _ignored, ...paper }: PaperRecord) => {
    const insert = target.current;
    if (!insert) return toast.error("Place the cursor and search again.");
    const resolve = (id: string) => toReference.mutate(id, {
      onSuccess: (reference) => {
        if (target.current !== insert) return toast.info("Reference saved without inserting into the draft.");
        if (insert(reference.cite_key)) {
          target.current = editor && citationTarget(editor);
          onInserted?.();
        }
      },
    });
    if (source_id) resolve(source_id);
    else add.mutate(paper, { onSuccess: (source) => resolve(source.id) });
  };
  return (
    <details className="mb-3 text-sm">
      <summary className="cursor-pointer py-2 font-semibold">Search papers and cite</summary>
      <SearchPanel projectId={section.project_id} canEdit={canEdit && !!editor && status !== "conflict"}
        citation={{
          selection: () => getSelection()?.text ?? "",
          onSearch: () => { target.current = editor && citationTarget(editor); },
          onCite: cite, pending: add.isPending || toReference.isPending,
        }} />
    </details>
  );
}
