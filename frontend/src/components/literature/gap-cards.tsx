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
import { SupportingSources } from "./supporting-sources";

export const GAP_LABEL = "Hypothesis — requires author validation";

export function GapCards({ projectId, gaps, previous = [], rows, canEdit }: {
  projectId: string; gaps: ResearchGap[]; previous?: ResearchGap[]; rows: LiteratureRow[]; canEdit: boolean;
}) {
  const update = useUpdateGap(projectId);
  if (!gaps.length && !previous.length) {
    return <EmptyState icon={Lightbulb} title="No gap hypotheses yet" description="Discovery proposes possible research gaps from the analysed literature. They are hypotheses for you to validate, never facts." />;
  }
  const groups = new Map<string, number[]>();
  gaps.forEach((gap, i) => {
    const category = gap.category || "Other hypotheses";
    groups.set(category, [...(groups.get(category) ?? []), i]);
  });
  const decide = (index: number, status: "accepted" | "rejected" | "hypothesis") =>
    update.mutate(
      { index, body: { status, gap_id: gaps[index].id } },
      { onSuccess: () => toast.success(status === "hypothesis" ? "Reset to hypothesis" : `Gap ${status}`) },
    );
  const renderGap = (i: number) => {
    const g = gaps[i];
    const status = g.status ?? "hypothesis";
    return (
          <Card key={g.id ?? i} className={status === "rejected" ? "opacity-60" : status === "accepted" ? "border-success/50" : undefined}>
            <CardHeader className="space-y-2 pb-3">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="warning">{status === "hypothesis" ? GAP_LABEL : "Hypothesis"}</Badge>
                {g.confidence && <Badge variant="outline">{humanize(String(g.confidence))} confidence</Badge>}
                {status !== "hypothesis" && <Badge variant={status === "accepted" ? "success" : "destructive"}>{humanize(status)} by author</Badge>}
              </div>
              <p className="font-serif text-[15px] font-medium leading-snug">{g.hypothesis}</p>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              {g.rationale && <p><span className="font-medium">Rationale: </span><span className="text-muted-foreground">{g.rationale}</span></p>}
              {g.potential_contribution && <p><span className="font-medium">Potential contribution: </span><span className="text-muted-foreground">{g.potential_contribution}</span></p>}
              <SupportingSources ids={g.supporting_sources} rows={rows} />
              {g.question && <p><strong>Candidate question:</strong> {g.question}</p>}
              {g.adopted_question && <p>Previously adopted: {g.adopted_question}</p>}
              {g.available === false ? <p className="text-warning">Evidence unavailable. Restore sources or rerun discovery.</p>
                : status === "accepted" && g.question && canEdit && <p>Review this question under Overview → Edit plan.</p>}
            </CardContent>
            {canEdit && (
              <CardFooter className="gap-2">
                {status !== "accepted" && <Button size="sm" variant="success" onClick={() => decide(i, "accepted")} disabled={update.isPending || g.available === false}><Check /> Accept</Button>}
                {status !== "rejected" && <Button size="sm" variant="outline" onClick={() => decide(i, "rejected")} disabled={update.isPending}><X /> Reject</Button>}
                {status !== "hypothesis" && <Button size="sm" variant="ghost" onClick={() => decide(i, "hypothesis")} disabled={update.isPending}>Reset</Button>}
              </CardFooter>
            )}
          </Card>
    );
  };
  return (
    <div className="space-y-4">
      <p className="text-sm">Search results cannot prove novelty. Review the supporting excerpts before deciding. Accepting a gap does not add a question to your plan.</p>
      {Array.from(groups, ([category, indices]) => (
        <section key={category}>
          <h2 className="mb-2 font-semibold">{category}</h2>
          <div className="grid gap-4 md:grid-cols-2">{indices.map(renderGap)}</div>
        </section>
      ))}
      {!!previous.length && <details>
        <summary>Earlier decisions outside this synthesis ({previous.length})</summary>
        {previous.map((g, i) => <p className="mt-2 text-sm" key={g.id ?? i}>
          {g.hypothesis} — {g.status}{g.notes && ` · ${g.notes}`}{g.adopted_question && ` · ${g.adopted_question}`}
        </p>)}
      </details>}
    </div>
  );
}
