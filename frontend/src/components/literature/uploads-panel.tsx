"use client";
import { useRef, useState } from "react";
import { FileText, RefreshCw, Trash2, UploadCloud } from "lucide-react";
import { toast } from "sonner";
import { useDocumentMutations, useDocuments } from "@/lib/api/research";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusDot } from "@/components/common/status-dot";
import { cn, formatDate, humanize } from "@/lib/utils";

const ACCEPT = ".pdf,.docx,.txt,.md,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain,text/markdown";
const EXT_RE = /\.(pdf|docx|txt|md)$/i;

export function UploadsPanel({ projectId, canEdit }: { projectId: string; canEdit: boolean }) {
  const { data, isLoading } = useDocuments(projectId);
  const m = useDocumentMutations(projectId);
  const inputRef = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);
  const [isStyle, setIsStyle] = useState(false);
  const [consent, setConsent] = useState(false);

  const upload = (files: FileList | File[] | null) => {
    if (!files) return;
    if (isStyle && !consent) {
      toast.error("Please confirm consent before uploading a style reference.");
      return;
    }
    for (const file of Array.from(files)) {
      if (!EXT_RE.test(file.name)) {
        toast.error(`${file.name}: only PDF, DOCX, TXT or MD files are supported`);
        continue;
      }
      m.upload.mutate(
        { file, isStyleReference: isStyle, styleConsent: isStyle && consent },
        { onSuccess: () => toast.success(`${file.name} uploaded — processing…`) },
      );
    }
  };

  return (
    <div className="space-y-4">
      {canEdit && (
        <>
          <div
            role="button"
            tabIndex={0}
            aria-label="Upload documents: drop files here or press Enter to browse"
            onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && inputRef.current?.click()}
            onClick={() => inputRef.current?.click()}
            onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files); }}
            className={cn(
              "flex cursor-pointer flex-col items-center gap-2 rounded-lg border-2 border-dashed p-8 text-center transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              drag ? "border-primary bg-primary/5" : "hover:border-primary/50",
            )}
          >
            <UploadCloud className="h-8 w-8 text-muted-foreground" aria-hidden />
            <p className="text-sm font-medium">Drop PDF, DOCX, TXT or Markdown files</p>
            <p className="text-xs text-muted-foreground">Papers are chunked into passages for evidence-grounded writing.</p>
            {m.upload.isPending && <p className="text-xs text-primary">Uploading…</p>}
            <input ref={inputRef} type="file" accept={ACCEPT} multiple hidden onChange={(e) => { upload(e.target.files); e.target.value = ""; }} />
          </div>
          <div className="space-y-2 rounded-lg border p-3">
            <label className="flex items-start gap-2 text-sm">
              <Checkbox checked={isStyle} onCheckedChange={(c) => { setIsStyle(c === true); if (!c) setConsent(false); }} className="mt-0.5" />
              <span>
                <span className="font-medium">This is a style reference</span>
                <span className="block text-xs text-muted-foreground">Your own previous writing, used only to learn your voice (sentence length, terminology) for this project.</span>
              </span>
            </label>
            {isStyle && (
              <label className="ml-6 flex items-start gap-2 rounded-md bg-warning/10 p-2 text-sm">
                <Checkbox checked={consent} onCheckedChange={(c) => setConsent(c === true)} className="mt-0.5" aria-required />
                <span className="text-xs">
                  I confirm I am the author of this text (or have the right to use it) and consent to it being analysed to build
                  a voice profile for this project. It will not be used to train models.
                </span>
              </label>
            )}
          </div>
        </>
      )}

      {isLoading && <Skeleton className="h-24" />}
      {data && data.length > 0 && (
        <ul className="divide-y rounded-lg border">
          {data.map((d) => (
            <li key={d.id} className="flex items-center gap-3 px-3 py-2.5">
              <FileText className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{d.filename}</p>
                <p className="text-xs text-muted-foreground">
                  {(d.size_bytes / 1024).toFixed(0)} KB{d.page_count ? ` · ${d.page_count} pages` : ""} · {formatDate(d.created_at)}
                  {d.error && <span className="text-destructive"> · {d.error}</span>}
                </p>
              </div>
              {d.is_style_reference && <Badge variant="accent">Style reference</Badge>}
              <span className="flex items-center gap-1.5 text-xs"><StatusDot status={d.status} /> {humanize(d.status)}</span>
              {canEdit && (
                <div className="flex gap-1">
                  {(d.status === "failed" || d.status === "ready") && (
                    <Button size="icon-sm" variant="ghost" aria-label={`Reprocess ${d.filename}`} onClick={() => m.reprocess.mutate(d.id)}><RefreshCw /></Button>
                  )}
                  <Button size="icon-sm" variant="ghost" aria-label={`Delete ${d.filename}`} onClick={() => m.remove.mutate(d.id)}><Trash2 /></Button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
