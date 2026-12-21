"use client";

import { useId, useState } from "react";
import Link from "next/link";
import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { RewriteJob } from "@/lib/api/rewrite";

export function HumanizationCheck({ job }: { job: Pick<RewriteJob, "id" | "sections"> }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const sections = job.sections.filter(s => !s.verbatim);
  const scored = sections.flatMap(s => {
    const score = s.quality?.scores?.naturalness;
    if (s.kept_original || s.quality?.status !== "ok" || typeof score !== "number" ||
        !Number.isFinite(score) || score < 0 || score > 100) return [];
    const words = s.rewritten?.match(/\S+/g)?.length ?? 0;
    return words ? [{ score, words, section: s }] : [];
  });
  const total = scored.reduce((sum, s) => sum + s.words, 0);
  const average = total ? Math.round(scored.reduce((sum, s) => sum + s.score * s.words, 0) / total) : null;

  return (
    <>
      <Button aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
        <Sparkles />Check Humanization
      </Button>
      <section id={id} hidden={!open} aria-label="Humanization review" className="w-full space-y-3 border-t pt-4 text-sm">
        <h3 className="font-semibold">
          {average === null ? "Naturalness score unavailable" : `Naturalness: ${average}/100`}
        </h3>
        <p>
          {scored.length} of {sections.length} editable sections scored. Retained passages, edits awaiting review
          and sections without a naturalness rating are excluded.
        </p>
        <p className="text-muted-foreground">
          {average === null ? "Re-check eligible sections to get a rating." :
            "This averages the reviewers’ natural wording ratings, weighted by draft word count."}
          {" "}It is not the percentage written by a human or an AI.
        </p>
        {scored.length > 0 && (
          <ul className="max-h-48 space-y-2 overflow-y-auto">
            {scored.map(({ section, score }) => (
              <li key={section.index} className="flex justify-between gap-4">
                <a href={`#sec-${section.index}`} className="text-primary underline">{section.heading}</a>
                <span className="tabular-nums">{score}/100</span>
              </li>
            ))}
          </ul>
        )}
        <Link className="inline-block text-primary underline" href={`/ai-detector?rewrite=${job.id}`}>
          View sentence highlights and explanations
        </Link>
      </section>
    </>
  );
}
