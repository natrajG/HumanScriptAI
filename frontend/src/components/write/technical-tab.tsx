"use client";
import { Microscope } from "lucide-react";
import { useTechnicalReview } from "@/lib/api/ai";
import { Button } from "@/components/ui/button";
import { humanize } from "@/lib/utils";
import { SeverityBadge, sortBySeverity } from "./quality-tab";
import { useSectionEditorContext } from "./workspace-context";

export function TechnicalTab() {
  const { section, flush } = useSectionEditorContext();
  const review = useTechnicalReview();
  const data = review.data;
  return (
    <div className="space-y-4">
      <p className="text-xs text-muted-foreground">
        A technical specialist agent checks the saved section for methodological gaps, unsupported technical claims and
        inconsistencies. It does not edit your text.
      </p>
      <Button onClick={async () => { await flush(); review.mutate(section.id); }} loading={review.isPending} disabled={!section.content_text.trim()} className="w-full">
        <Microscope className="mr-1.5 h-4 w-4" /> Run technical review
      </Button>
      {!section.content_text.trim() && <p className="text-xs text-muted-foreground">The section is empty — write or generate content first.</p>}
      {data && (
        <div className="space-y-4">
          {data.summary && <p className="rounded-md bg-muted/50 p-3 text-sm">{data.summary}</p>}
          {data.missing_details && data.missing_details.length > 0 && (
            <div>
              <h3 className="mb-1 text-sm font-semibold">Missing details</h3>
              <ul className="list-disc space-y-1 pl-5 text-sm">{data.missing_details.map((m, i) => <li key={i}>{m}</li>)}</ul>
            </div>
          )}
          <div>
            <h3 className="mb-2 text-sm font-semibold">Issues ({data.issues?.length ?? 0})</h3>
            {!data.issues?.length ? (
              <p className="text-sm text-muted-foreground">No technical issues reported.</p>
            ) : (
              <ul className="space-y-2">
                {sortBySeverity(data.issues).map((iss, i) => (
                  <li key={i} className="rounded-md border p-2 text-sm">
                    <div className="flex items-center gap-2">
                      <SeverityBadge severity={iss.severity} />
                      {iss.category && <span className="text-xs text-muted-foreground">{humanize(iss.category)}</span>}
                    </div>
                    {iss.excerpt && <p className="mt-1 border-l-2 pl-2 text-xs italic text-muted-foreground">{iss.excerpt}</p>}
                    {iss.problem && <p className="mt-1">{iss.problem}</p>}
                    {iss.suggestion && <p className="mt-1 text-xs"><span className="font-medium">Suggestion:</span> {iss.suggestion}</p>}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
