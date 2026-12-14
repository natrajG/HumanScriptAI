"use client";
import { Check, Lightbulb, X } from "lucide-react";
import { toast } from "sonner";
import { useUpdateGap } from "@/lib/api/research";
import type { LiteratureRow, ResearchGap } from "@/lib/types";
import { Card, CardContent, CardFooter, CardHeader } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/common/empty-state";
import { humanize } from "@/lib/utils";

export const GAP_LABEL = "Hypothesis — requires author validation";

export function GapCards({ projectId, gaps, rows, canEdit }: { projectId: string; gaps: ResearchGap[]; rows: LiteratureRow[]; canEdit: boolean }) {
  const update = useUpdateGap(projectId);
  if (!gaps.length) {
    return <EmptyState icon={Lightbulb} title="No gap hypotheses yet" description="Discovery proposes possible research gaps from the analysed literature. They are hypotheses for you to validate, never facts." />;
  }
  const titleOf = (id: string) => rows.find((r) => r.source_id === id)?.title;
  const decide = (index: number, status: "accepted" | "rejected" | "hypothesis") =>
    update.mutate(
      { index, body: { status, author_validated: status === "accepted" } },
      { onSuccess: () => toast.success(status === "hypothesis" ? "Reset to hypothesis" : `Gap ${status}`) },
    );
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {gaps.map((g, i) => {
        const status = g.status ?? "hypothesis";
        return (
          <Card key={i} className={status === "rejected" ? "opacity-60" : status === "accepted" ? "border-success/50" : undefined}>
            <CardHeader className="space-y-2 pb-3">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="warning">{GAP_LABEL}</Badge>
                {g.confidence && <Badge variant="outline">{humanize(String(g.confidence))} confidence</Badge>}
                {status !== "hypothesis" && <Badge variant={status === "accepted" ? "success" : "destructive"}>{humanize(status)} by author</Badge>}
              </div>
              <p className="font-serif text-[15px] font-medium leading-snug">{g.hypothesis}</p>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              {g.rationale && <p><span className="font-medium">Rationale: </span><span className="text-muted-foreground">{g.rationale}</span></p>}
              {g.potential_contribution && <p><span className="font-medium">Potential contribution: </span><span className="text-muted-foreground">{g.potential_contribution}</span></p>}
              {!!g.supporting_sources?.length && (
                <div>
                  <p className="text-xs font-medium">Based on</p>
                  <ul className="list-disc pl-5 text-xs text-muted-foreground">
                    {g.supporting_sources.map((s) => <li key={s}>{titleOf(s) ?? "Source no longer in library"}</li>)}
                  </ul>
                </div>
              )}
            </CardContent>
            {canEdit && (
              <CardFooter className="gap-2">
                {status !== "accepted" && <Button size="sm" variant="success" onClick={() => decide(i, "accepted")} disabled={update.isPending}><Check /> Accept</Button>}
                {status !== "rejected" && <Button size="sm" variant="outline" onClick={() => decide(i, "rejected")} disabled={update.isPending}><X /> Reject</Button>}
                {status !== "hypothesis" && <Button size="sm" variant="ghost" onClick={() => decide(i, "hypothesis")} disabled={update.isPending}>Reset</Button>}
              </CardFooter>
            )}
          </Card>
        );
      })}
    </div>
  );
}
