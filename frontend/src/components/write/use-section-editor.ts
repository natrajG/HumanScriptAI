"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { useEditor, type Editor } from "@tiptap/react";
import { closeHistory } from "@tiptap/pm/history";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { manuscriptExtensions } from "@/components/editor/extensions";
import { docToCiteText } from "@/components/editor/text-convert";
import { mergeSection, projectsApi } from "@/lib/api/projects";
import { ApiError, errorMessage } from "@/lib/api-client";
import { qk } from "@/lib/api/keys";
import type { ChangeSource, SectionOut } from "@/lib/types";

export const AUTOSAVE_DELAY_MS = 2500;

export type SaveStatus = "saved" | "dirty" | "saving" | "error" | "conflict";

export interface EditorSelection { from: number; to: number; text: string }

export interface ApplyAIOptions {
  html: string;
  changeSource: Extract<ChangeSource, "ai_generate" | "ai_edit">;
  aiLogId: string | null;
  /** Guided additions append after the final block, never replacing the selected passage. */
  append?: boolean;
  range?: { from: number; to: number };
  /** Text the range held when the AI request was made — guards against stale ranges. */
  expectedText?: string;
  summary?: string;
}

export interface SectionEditorController {
  editor: Editor | null;
  section: SectionOut;
  version: number;
  status: SaveStatus;
  lastSavedAt: Date | null;
  conflictVersion: number | null;
  canEdit: boolean;
  getSelection: () => EditorSelection | null;
  getText: () => string;
  flush: () => Promise<void>;
  applyAI: (opts: ApplyAIOptions) => Promise<boolean>;
  decideFinding: (reviewId: string, index: number, decision: "accept" | "reject",
    version: number, quote: string, replacement: string) => Promise<void>;
  reloadFromServer: (sec?: SectionOut) => Promise<void>;
}

export function reviewRange(ed: Editor, quote: string) {
  if (!quote || quote.includes("[@")) return null;
  const matches: { from: number; to: number }[] = [];
  ed.state.doc.descendants((node, pos, parent) => {
    if (!node.isText || !node.text || parent?.type.spec.code ||
      node.marks.some((m) => m.type.name === "link" || m.type.name === "code")) return;
    let start = node.text.indexOf(quote);
    while (start >= 0 && matches.length < 2) {
      matches.push({ from: pos + start, to: pos + start + quote.length });
      start = node.text.indexOf(quote, start + 1);
    }
  });
  return matches.length === 1 ? matches[0] : null;
}

/**
 * TipTap editor bound to one section: debounced autosave with optimistic concurrency (base_version),
 * serialized saves, conflict detection (409) and explicit AI-acceptance saves.
 */
export function useSectionEditor(projectId: string, section: SectionOut, canEdit: boolean): SectionEditorController {
  const qc = useQueryClient();
  const versionRef = useRef(section.version);
  const [version, setVersion] = useState(section.version);
  const [status, setStatus] = useState<SaveStatus>("saved");
  const [lastSavedAt, setLastSavedAt] = useState<Date | null>(null);
  const [conflictVersion, setConflictVersion] = useState<number | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const dirty = useRef(false);
  const conflict = useRef(false);
  const chain = useRef<Promise<unknown>>(Promise.resolve());
  const suppress = useRef(false);
  const editorRef = useRef<Editor | null>(null);

  const setVer = (v: number) => {
    versionRef.current = v;
    setVersion(v);
  };

  const savedSection = useCallback((sec: SectionOut) => {
    setVer(sec.version);
    mergeSection(qc, projectId, sec);
    qc.invalidateQueries({ queryKey: qk.versions(sec.id) });
    qc.invalidateQueries({ queryKey: qk.projects.assets(projectId) });
    qc.invalidateQueries({ queryKey: qk.projects.preview(projectId, "markdown") });
    qc.invalidateQueries({ queryKey: qk.projects.preview(projectId, "latex") });
    qc.invalidateQueries({ queryKey: qk.projects.references(projectId), refetchType: "none" });
    setLastSavedAt(new Date());
    setStatus(dirty.current ? "dirty" : "saved");
  }, [projectId, qc]);

  const enqueue = useCallback(
    (body: { content_html: string; change_source: ChangeSource; ai_log_id?: string | null; summary?: string }) => {
      const run = async (): Promise<boolean> => {
        if (conflict.current) return false;
        setStatus("saving");
        try {
          const sec = await projectsApi.updateSection(section.id, { ...body, base_version: versionRef.current });
          savedSection(sec);
          return true;
        } catch (e) {
          if (e instanceof ApiError && e.status === 409) {
            conflict.current = true;
            const d = e.rawDetail as { version?: number } | undefined;
            setConflictVersion(typeof d?.version === "number" ? d.version : null);
            setStatus("conflict");
          } else {
            setStatus("error");
            toast.error(`Could not save: ${errorMessage(e)}`);
          }
          return false;
        }
      };
      const p = chain.current.then(run, run);
      chain.current = p;
      return p;
    },
    [savedSection, section.id],
  );

  const saveNow = useCallback(async () => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    const ed = editorRef.current;
    if (!dirty.current || !ed || conflict.current) return;
    dirty.current = false;
    await enqueue({ content_html: ed.getHTML(), change_source: "autosave" });
  }, [enqueue]);

  const editor = useEditor({
    extensions: manuscriptExtensions(undefined, projectId),
    content: section.content_html || "",
    editable: canEdit,
    immediatelyRender: false,
    editorProps: {
      attributes: {
        class: "prose-manuscript min-h-[50vh] focus:outline-none",
        "aria-label": `${section.title} content`,
        role: "textbox",
        "aria-multiline": "true",
        spellcheck: "true",
      },
    },
    onUpdate: () => {
      if (suppress.current || conflict.current) return;
      dirty.current = true;
      setStatus("dirty");
      if (timer.current) clearTimeout(timer.current);
      timer.current = setTimeout(() => void saveNow(), AUTOSAVE_DELAY_MS);
    },
  });
  editorRef.current = editor;

  useEffect(() => {
    editor?.setEditable(canEdit, false);
  }, [editor, canEdit]);

  // Flush pending edits when switching sections/unmounting; warn before closing with unsaved changes.
  useEffect(() => {
    const beforeUnload = (e: BeforeUnloadEvent) => {
      if (dirty.current || status === "saving") e.preventDefault();
    };
    window.addEventListener("beforeunload", beforeUnload);
    return () => window.removeEventListener("beforeunload", beforeUnload);
  }, [status]);
  useEffect(() => () => void saveNow(), [saveNow]);

  const setContentSilently = (html: string) => {
    const ed = editorRef.current;
    if (!ed) return;
    suppress.current = true;
    ed.commands.setContent(html || "", false);
    suppress.current = false;
  };

  const reloadFromServer = useCallback(
    async (sec?: SectionOut) => {
      if (timer.current) clearTimeout(timer.current);
      const fresh = sec ?? (await projectsApi.getSection(section.id));
      dirty.current = false;
      conflict.current = false;
      setConflictVersion(null);
      setContentSilently(fresh.content_html);
      setVer(fresh.version);
      mergeSection(qc, projectId, fresh);
      setStatus("saved");
    },
    [projectId, qc, section.id],
  );

  const getSelection = useCallback((): EditorSelection | null => {
    const ed = editorRef.current;
    if (!ed) return null;
    const { from, to, empty } = ed.state.selection;
    if (empty) return null;
    const text = docToCiteText(ed.state.doc, from, to);
    return text.trim() ? { from, to, text } : null;
  }, []);

  const getText = useCallback(() => (editorRef.current ? docToCiteText(editorRef.current.state.doc) : ""), []);

  const applyAI = useCallback(
    async ({ html, changeSource, aiLogId, append, range, expectedText, summary }: ApplyAIOptions) => {
      const ed = editorRef.current;
      if (!ed || !canEdit) return false;
      if (conflict.current) {
        toast.error("Resolve the edit conflict (reload the section) before accepting AI text.");
        return false;
      }
      if (expectedText !== undefined) {
        const doc = ed.state.doc;
        if ((range && range.to > doc.content.size) || docToCiteText(doc, range?.from, range?.to).trim() !== expectedText.trim()) {
          toast.error("The text changed since the request. Review the current text and try again.");
          return false;
        }
      }
      const position = append && !ed.isEmpty ? ed.state.doc.content.size : range;
      if (typeof position !== "number") {
        let hasAsset = false;
        ed.state.doc.nodesBetween(range?.from ?? 0, range?.to ?? ed.state.doc.content.size, node => {
          if (node.type.name === "assetBlock" || node.type.name === "assetRef") hasAsset = true;
        });
        if (hasAsset) {
          toast.error("Select text without figures, tables or cross-references before applying AI edits.");
          return false;
        }
      }
      if (position !== undefined) {
        suppress.current = true;
        try {
          if (!ed.chain().focus().insertContentAt(position, html).run()) {
            toast.error("Could not insert this proposal. Review the editor and try again.");
            return false;
          }
        } finally {
          suppress.current = false;
        }
      } else {
        setContentSilently(html);
      }
      if (timer.current) clearTimeout(timer.current);
      dirty.current = false;
      return enqueue({ content_html: ed.getHTML(), change_source: changeSource, ai_log_id: aiLogId, summary });
    },
    [canEdit, enqueue],
  );

  const decideFinding: SectionEditorController["decideFinding"] = async (reviewId, index, decision, expected, quote, after) => {
    const ed = editorRef.current;
    if (!ed || !ed.isEditable || !canEdit || dirty.current || conflict.current ||
      status !== "saved" || expected !== versionRef.current) {
      toast.error("Save the current text and request a fresh review.");
      return;
    }
    const { doc, selection } = ed.state;
    const range = reviewRange(ed, quote);
    if (decision === "accept" && (!range || selection.from !== range.from || selection.to !== range.to)) {
      toast.error("Select the exact reviewed passage before accepting.");
      return;
    }
    ed.setEditable(false, false);
    setStatus("saving");
    let confirmed = false;
    try {
      const saved = await projectsApi.decideFinding(section.id, reviewId, index, decision, expected);
      confirmed = true;
      if (decision === "accept" && range && !ed.isDestroyed) {
        if (ed.state.doc !== doc) {
          conflict.current = true;
          setStatus("conflict");
          toast.error("The editor changed during saving. Reload the saved correction.");
          return;
        }
        // Commit the local undo step only after the server accepts the versioned change.
        const marks = doc.resolve(range.from).nodeAfter?.marks;
        const tr = closeHistory(ed.state.tr).replaceWith(range.from, range.to, ed.schema.text(after, marks));
        suppress.current = true;
        ed.view.dispatch(tr);
        ed.view.dispatch(closeHistory(ed.state.tr));
      }
      if (decision === "accept") savedSection(saved);
      else setStatus("saved");
      toast.success(decision === "accept" ? "Correction saved. Other suggestions need a fresh review." : "Suggestion rejected.");
    } catch (error) {
      if (decision === "accept" && (confirmed || !(error instanceof ApiError) || error.status >= 500)) {
        conflict.current = true;
        setStatus("conflict");
        toast.error("Could not confirm the editor matches the saved correction. Reload the section.");
      } else {
        setStatus("saved");
        toast.error(errorMessage(error));
      }
    } finally {
      suppress.current = false;
      if (!ed.isDestroyed) ed.setEditable(true, false);
      qc.invalidateQueries({ queryKey: qk.projects.reviews(projectId, "coverage") });
    }
  };

  return {
    editor,
    section,
    version,
    status,
    lastSavedAt,
    conflictVersion,
    canEdit,
    getSelection,
    getText,
    flush: saveNow,
    applyAI,
    decideFinding,
    reloadFromServer,
  };
}
