"use client";
import { useEffect } from "react";
import { EditorContent, useEditor } from "@tiptap/react";
import { manuscriptExtensions } from "./extensions";
import { cn } from "@/lib/utils";

/**
 * Read-only rendering of manuscript HTML through the editor schema (which also acts as a whitelist —
 * unknown tags/attributes are dropped), with citation chips and placeholder highlighting.
 */
export function ManuscriptPreview({ html, className, label = "Preview", projectId }: {
  html: string; className?: string; label?: string; projectId?: string;
}) {
  const editor = useEditor({
    extensions: manuscriptExtensions("", projectId),
    content: html,
    editable: false,
    immediatelyRender: false,
    editorProps: { attributes: { class: "prose-manuscript focus:outline-none", "aria-label": label, "aria-readonly": "true" } },
  });
  useEffect(() => {
    if (editor && !editor.isDestroyed && editor.getHTML() !== html) editor.commands.setContent(html, false);
  }, [editor, html]);
  return <EditorContent editor={editor} className={cn("manuscript text-[0.95rem]", className)} />;
}
