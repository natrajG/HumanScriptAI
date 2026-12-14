"use client";
import { useEffect, useState } from "react";
import { CheckCircle2, MessageSquare, RotateCcw, Trash2 } from "lucide-react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useComments, useCommentMutations } from "@/lib/api/projects";
import { useMe } from "@/lib/api/auth";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorState } from "@/components/common/empty-state";
import { cn, relativeTime } from "@/lib/utils";
import { useSectionEditorContext } from "./workspace-context";

const commentSchema = z.object({ body: z.string().trim().min(1, "Write a comment").max(5000) });

export function CommentsSheet({
  open, onOpenChange, canComment,
}: { open: boolean; onOpenChange: (o: boolean) => void; canComment: boolean }) {
  const ctl = useSectionEditorContext();
  const projectId = ctl.section.project_id;
  const comments = useComments(projectId, ctl.section.id, open);
  const { add, update, remove } = useCommentMutations(projectId);
  const { data: me } = useMe();
  const [showResolved, setShowResolved] = useState(false);
  const [quote, setQuote] = useState<string | null>(null);
  const form = useForm<{ body: string }>({ resolver: zodResolver(commentSchema), defaultValues: { body: "" } });

  const { getSelection } = ctl;
  useEffect(() => {
    if (open) setQuote(getSelection()?.text.slice(0, 500) ?? null);
  }, [open, getSelection]);

  const list = (comments.data ?? []).filter((c) => showResolved || !c.resolved);

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent className="flex w-full flex-col sm:max-w-md">
        <SheetHeader>
          <SheetTitle className="flex items-center gap-2"><MessageSquare className="h-4 w-4" /> Comments</SheetTitle>
          <SheetDescription>Discussion on “{ctl.section.title}”.</SheetDescription>
        </SheetHeader>
        <div className="mt-3 flex items-center gap-2">
          <Switch id="show-resolved" checked={showResolved} onCheckedChange={setShowResolved} />
          <Label htmlFor="show-resolved" className="text-sm">Show resolved</Label>
        </div>
        <ScrollArea className="mt-3 min-h-0 flex-1">
          {comments.isLoading ? (
            <div className="space-y-2">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-16" />)}</div>
          ) : comments.error ? (
            <ErrorState error={comments.error} onRetry={() => comments.refetch()} />
          ) : list.length === 0 ? (
            <p className="py-6 text-center text-sm text-muted-foreground">No comments yet.</p>
          ) : (
            <ul className="space-y-3 pr-3">
              {list.map((c) => (
                <li key={c.id} className={cn("rounded-lg border p-3", c.resolved && "opacity-60")}>
                  <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
                    <span className="font-medium text-foreground">{c.author_name ?? "Unknown"}</span>
                    <span>{relativeTime(c.created_at)}</span>
                  </div>
                  {c.quote && <blockquote className="mt-2 border-l-2 pl-2 text-xs italic text-muted-foreground">{c.quote}</blockquote>}
                  <p className="mt-2 whitespace-pre-wrap text-sm">{c.body}</p>
                  {canComment && (
                    <div className="mt-2 flex gap-1">
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => update.mutate({ id: c.id, body: { resolved: !c.resolved } })}
                      >
                        {c.resolved ? <><RotateCcw className="mr-1 h-3.5 w-3.5" />Reopen</> : <><CheckCircle2 className="mr-1 h-3.5 w-3.5" />Resolve</>}
                      </Button>
                      {me?.id === c.author_id && (
                        <Button size="sm" variant="ghost" aria-label="Delete comment" onClick={() => remove.mutate(c.id)}>
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      )}
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </ScrollArea>
        {canComment && (
          <form
            className="mt-3 space-y-2 border-t pt-3"
            onSubmit={form.handleSubmit((v) =>
              add.mutate(
                { body: v.body, section_id: ctl.section.id, quote },
                { onSuccess: () => { form.reset(); setQuote(null); } },
              ),
            )}
          >
            {quote && (
              <div className="flex items-start gap-2 rounded-md bg-muted p-2 text-xs italic text-muted-foreground">
                <span className="line-clamp-3 flex-1">“{quote}”</span>
                <button type="button" className="not-italic underline" onClick={() => setQuote(null)}>Remove</button>
              </div>
            )}
            <Label htmlFor="comment-body" className="sr-only">New comment</Label>
            <Textarea id="comment-body" rows={3} placeholder="Add a comment…" {...form.register("body")} aria-invalid={!!form.formState.errors.body} />
            {form.formState.errors.body && <p className="text-xs text-destructive">{form.formState.errors.body.message}</p>}
            <Button type="submit" size="sm" loading={add.isPending}>Comment</Button>
          </form>
        )}
      </SheetContent>
    </Sheet>
  );
}
