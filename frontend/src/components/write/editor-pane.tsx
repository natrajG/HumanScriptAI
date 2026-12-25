"use client";
import { useState } from "react";
import Link from "next/link";
import { EditorContent } from "@tiptap/react";
import { AlertTriangle, History, MessageSquare, RefreshCw } from "lucide-react";
import { useSectionMutations } from "@/lib/api/projects";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { EditorToolbar } from "@/components/editor/editor-toolbar";
import { CitationPicker } from "./citation-picker";
import { AssetPicker } from "./asset-picker";
import { citationTarget } from "./citation-search";
import { SaveIndicator } from "./save-indicator";
import { SectionBrief } from "./section-brief";
import { VersionsSheet } from "./versions-sheet";
import { CommentsSheet } from "./comments-sheet";
import { useSectionEditorContext } from "./workspace-context";
import { humanize } from "@/lib/utils";

const STATUSES = ["empty", "drafted", "approved"] as const;

export function EditorPane({ canComment }: { canComment: boolean }) {
  const ctl = useSectionEditorContext();
  const { editor, section, canEdit } = ctl;
  const { update } = useSectionMutations(section.project_id);
  const [versionsOpen, setVersionsOpen] = useState(false);
  const [commentsOpen, setCommentsOpen] = useState(false);
  const words = (editor?.storage.characterCount?.words?.() as number | undefined) ?? 0;
  const target = section.word_target;

  return (
    <section aria-label="Editor" className="flex h-full min-h-0 flex-col">
      <div className="flex flex-wrap items-center gap-2 border-b px-4 py-2">
        <h1 className="mr-auto truncate font-serif text-lg font-semibold" title={section.title}>{section.number && `${section.number} `}{section.title}</h1>
        <SaveIndicator status={ctl.status} lastSavedAt={ctl.lastSavedAt} />
        {ctl.status === "saved" && <Button asChild size="sm" variant="outline">
          <Link href={`/projects/${section.project_id}/assessments?section=${section.id}`}>Assess Document</Link>
        </Button>}
        <Badge variant="outline" className="hidden sm:inline-flex" title="Content origin">{humanize(section.origin)}</Badge>
        <Select
          value={STATUSES.includes(section.status as (typeof STATUSES)[number]) ? section.status : undefined}
          onValueChange={(v) => update.mutate({ sectionId: section.id, body: { status: v as (typeof STATUSES)[number] } })}
          disabled={!canEdit}
        >
          <SelectTrigger className="h-8 w-32" aria-label="Section status">
            <SelectValue placeholder={humanize(section.status)} />
          </SelectTrigger>
          <SelectContent>
            {STATUSES.map((s) => <SelectItem key={s} value={s}>{humanize(s)}</SelectItem>)}
          </SelectContent>
        </Select>
        <Button size="sm" variant="ghost" onClick={() => setVersionsOpen(true)}>
          <History className="mr-1.5 h-4 w-4" /> History
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setCommentsOpen(true)}>
          <MessageSquare className="mr-1.5 h-4 w-4" /> Comments
        </Button>
      </div>

      {ctl.status === "conflict" && (
        <div role="alert" className="flex flex-wrap items-center gap-3 border-b border-warning/40 bg-warning/10 px-4 py-2 text-sm">
          <AlertTriangle className="h-4 w-4 text-warning" aria-hidden />
          <span className="flex-1">
            This section was changed elsewhere{ctl.conflictVersion ? ` (now version ${ctl.conflictVersion})` : ""}. Autosave is paused.
            Copy any text you want to keep, then reload the latest version.
          </span>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              const text = ctl.getText();
              void navigator.clipboard?.writeText(text);
            }}
          >
            Copy my text
          </Button>
          <Button size="sm" onClick={() => void ctl.reloadFromServer()}>
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" /> Reload latest
          </Button>
        </div>
      )}

      {!canEdit && (
        <div className="border-b bg-muted/50 px-4 py-1.5 text-xs text-muted-foreground">
          Read-only — your role on this project does not allow editing.
        </div>
      )}

      <EditorToolbar
        editor={editor}
        disabled={!canEdit}
        extra={<>
          <CitationPicker
            projectId={section.project_id}
            disabled={!canEdit || !editor || ctl.status === "conflict"}
            onInsert={(r) => { if (editor) citationTarget(editor)(r.cite_key); }}
          />
          <AssetPicker />
        </>}
      />

      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-3xl space-y-4 px-6 py-6">
          <SectionBrief key={section.id} section={section} canEdit={canEdit} />
          <EditorContent editor={editor} className="manuscript" />
        </div>
      </div>

      <div className="flex items-center justify-between border-t px-4 py-1.5 text-xs text-muted-foreground">
        <span className="tabular-nums">
          {words.toLocaleString()} words{target ? ` of ${target.toLocaleString()} target` : ""}
        </span>
        <span>v{ctl.version} · autosaves 2.5 s after you stop typing</span>
      </div>

      <VersionsSheet open={versionsOpen} onOpenChange={setVersionsOpen} />
      <CommentsSheet open={commentsOpen} onOpenChange={setCommentsOpen} canComment={canComment} />
    </section>
  );
}
