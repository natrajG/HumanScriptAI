"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { useEditor, type Editor } from "@tiptap/react";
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
  /** Replace only this range (selection-based edits); otherwise the whole section content is replaced. */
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
  reloadFromServer: (sec?: SectionOut) => Promise<void>;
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

  const enqueue = useCallback(
    (body: { content_html: string; change_source: ChangeSource; ai_log_id?: string | null; summary?: string }) => {
      const run = async (): Promise<boolean> => {
        if (conflict.current) return false;
        setStatus("saving");
        try {
          const sec = await projectsApi.updateSection(section.id, { ...body, base_version: versionRef.current });
          setVer(sec.version);
          mergeSection(qc, projectId, sec);
          qc.invalidateQueries({ queryKey: qk.versions(section.id) });
          setLastSavedAt(new Date());
          setStatus(dirty.current ? "dirty" : "saved");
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
    [projectId, qc, section.id],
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
    extensions: manuscriptExtensions(),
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
    editor?.setEditable(canEdit);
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
    async ({ html, changeSource, aiLogId, range, expectedText, summary }: ApplyAIOptions) => {
      const ed = editorRef.current;
      if (!ed || !canEdit) return false;
      if (conflict.current) {
        toast.error("Resolve the edit conflict (reload the section) before accepting AI text.");
        return false;
      }
      if (timer.current) clearTimeout(timer.current);
      if (range) {
        const current = docToCiteText(ed.state.doc, range.from, Math.min(range.to, ed.state.doc.content.size));
        if (expectedText !== undefined && current.trim() !== expectedText.trim()) {
          toast.error("The selected text changed since the request. Select the passage again and retry.");
          return false;
        }
        suppress.current = true;
        ed.chain().focus().insertContentAt(range, html).run();
        suppress.current = false;
      } else {
        setContentSilently(html);
      }
      dirty.current = false;
      return enqueue({ content_html: ed.getHTML(), change_source: changeSource, ai_log_id: aiLogId, summary });
    },
    [canEdit, enqueue],
  );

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
    reloadFromServer,
  };
}
