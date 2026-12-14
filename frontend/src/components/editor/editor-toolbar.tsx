"use client";
import type { Editor } from "@tiptap/react";
import {
  AlignCenter, AlignJustify, AlignLeft, AlignRight, Bold, Heading2, Heading3, Italic, Link2, List, ListOrdered, Quote,
  Redo2, Underline as UnderlineIcon, Undo2, Unlink,
} from "lucide-react";
import { Separator } from "@/components/ui/separator";
import { SimpleTooltip } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";

function Tool({ label, active, disabled, onClick, children }: { label: string; active?: boolean; disabled?: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <SimpleTooltip content={label}>
      <button
        type="button"
        aria-label={label}
        aria-pressed={active}
        disabled={disabled}
        onMouseDown={(e) => e.preventDefault()}
        onClick={onClick}
        className={cn(
          "grid h-8 w-8 place-items-center rounded-md text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-40",
          active && "bg-secondary text-foreground",
        )}
      >
        {children}
      </button>
    </SimpleTooltip>
  );
}

export function EditorToolbar({ editor, extra, disabled }: { editor: Editor | null; extra?: React.ReactNode; disabled?: boolean }) {
  if (!editor) return <div className="h-10 border-b" />;
  const c = () => editor.chain().focus();
  const off = disabled || !editor.isEditable;
  const setLink = () => {
    const prev = editor.getAttributes("link").href as string | undefined;
    const url = window.prompt("Link URL (https://…)", prev ?? "https://");
    if (url === null) return;
    if (!url || url === "https://") c().extendMarkRange("link").unsetLink().run();
    else if (/^(https?:\/\/|mailto:)/i.test(url)) c().extendMarkRange("link").setLink({ href: url }).run();
  };
  return (
    <div role="toolbar" aria-label="Formatting" className="flex flex-wrap items-center gap-0.5 border-b px-2 py-1">
      <Tool label="Undo (Ctrl+Z)" disabled={off || !editor.can().undo()} onClick={() => c().undo().run()}><Undo2 className="h-4 w-4" /></Tool>
      <Tool label="Redo (Ctrl+Shift+Z)" disabled={off || !editor.can().redo()} onClick={() => c().redo().run()}><Redo2 className="h-4 w-4" /></Tool>
      <Separator orientation="vertical" className="mx-1 h-5" />
      <Tool label="Bold (Ctrl+B)" active={editor.isActive("bold")} disabled={off} onClick={() => c().toggleBold().run()}><Bold className="h-4 w-4" /></Tool>
      <Tool label="Italic (Ctrl+I)" active={editor.isActive("italic")} disabled={off} onClick={() => c().toggleItalic().run()}><Italic className="h-4 w-4" /></Tool>
      <Tool label="Underline (Ctrl+U)" active={editor.isActive("underline")} disabled={off} onClick={() => c().toggleUnderline().run()}><UnderlineIcon className="h-4 w-4" /></Tool>
      <Separator orientation="vertical" className="mx-1 h-5" />
      <Tool label="Heading" active={editor.isActive("heading", { level: 2 })} disabled={off} onClick={() => c().toggleHeading({ level: 2 }).run()}><Heading2 className="h-4 w-4" /></Tool>
      <Tool label="Subheading" active={editor.isActive("heading", { level: 3 })} disabled={off} onClick={() => c().toggleHeading({ level: 3 }).run()}><Heading3 className="h-4 w-4" /></Tool>
      <Tool label="Bullet list" active={editor.isActive("bulletList")} disabled={off} onClick={() => c().toggleBulletList().run()}><List className="h-4 w-4" /></Tool>
      <Tool label="Numbered list" active={editor.isActive("orderedList")} disabled={off} onClick={() => c().toggleOrderedList().run()}><ListOrdered className="h-4 w-4" /></Tool>
      <Tool label="Quote" active={editor.isActive("blockquote")} disabled={off} onClick={() => c().toggleBlockquote().run()}><Quote className="h-4 w-4" /></Tool>
      <Separator orientation="vertical" className="mx-1 h-5" />
      <Tool label="Insert link" active={editor.isActive("link")} disabled={off} onClick={setLink}><Link2 className="h-4 w-4" /></Tool>
      {editor.isActive("link") && <Tool label="Remove link" disabled={off} onClick={() => c().unsetLink().run()}><Unlink className="h-4 w-4" /></Tool>}
      <Separator orientation="vertical" className="mx-1 h-5" />
      <Tool label="Align left" active={editor.isActive({ textAlign: "left" })} disabled={off} onClick={() => c().setTextAlign("left").run()}><AlignLeft className="h-4 w-4" /></Tool>
      <Tool label="Align center" active={editor.isActive({ textAlign: "center" })} disabled={off} onClick={() => c().setTextAlign("center").run()}><AlignCenter className="h-4 w-4" /></Tool>
      <Tool label="Align right" active={editor.isActive({ textAlign: "right" })} disabled={off} onClick={() => c().setTextAlign("right").run()}><AlignRight className="h-4 w-4" /></Tool>
      <Tool label="Justify" active={editor.isActive({ textAlign: "justify" })} disabled={off} onClick={() => c().setTextAlign("justify").run()}><AlignJustify className="h-4 w-4" /></Tool>
      {extra && <><Separator orientation="vertical" className="mx-1 h-5" />{extra}</>}
    </div>
  );
}
