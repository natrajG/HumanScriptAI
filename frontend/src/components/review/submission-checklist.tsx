"use client";
import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { qk } from "@/lib/api/keys";
import { outputApi } from "@/lib/api/output";
import type { SubmissionChecklist } from "@/lib/types";
import { formatDate } from "@/lib/utils";

const link = "text-primary underline";

function destination(base: string, issue: SubmissionChecklist["issues"][number]) {
  const key = encodeURIComponent(issue.key ?? "");
  switch (issue.target) {
    case "write": return `${base}/write${key ? `?section=${key}` : ""}`;
    case "reference": return `${base}/references${key ? `?cite=${key}` : ""}`;
    case "evidence": return `${base}/references?claim=${key}`;
    case "plan": return base;
  }
}

function JudgmentForm({ projectId, revision, refresh }: {
  projectId: string; revision: string; refresh: () => void;
}) {
  const [note, setNote] = useState("");
  const record = useMutation({
    mutationFn: (outcome: "revise" | "reviewed") => outputApi.judgment(projectId, { revision, outcome, note: note.trim() }),
    onSuccess: () => { setNote(""); refresh(); },
  });
  return <details>
    <summary className="cursor-pointer">Record my scientific review</summary>
    <p className="my-2">Describe your judgment of the methods, evidence, conclusions and limitations.
      This note is shared with project members. Record only your own assessment.</p>
    <Textarea aria-label="Scientific review note" maxLength={1500} value={note}
      disabled={record.isPending} onChange={(e) => setNote(e.target.value)} />
    <div className="mt-2 flex flex-wrap gap-2">
      <Button size="sm" disabled={!note.trim() || record.isPending}
        onClick={() => record.mutate("revise")}>Revision needed</Button>
      <Button size="sm" variant="outline" disabled={!note.trim() || record.isPending}
        onClick={() => record.mutate("reviewed")}>Record reviewed</Button>
    </div>
    {record.error && <p role="alert">{record.error.message}</p>}
  </details>;
}

export function SubmissionPanel({ projectId, canReview }: { projectId: string; canReview: boolean }) {
  const base = `/projects/${projectId}`;
  const query = useQuery({
    queryKey: qk.projects.checklist(projectId), queryFn: () => outputApi.checklist(projectId),
    staleTime: 0, refetchOnWindowFocus: true,
  });
  const data = query.data;
  const groups = new Set(data?.issues.map((issue) => issue.group));
  return <section id="submission-checklist" className="mb-6 scroll-mt-20 space-y-3 rounded-lg border p-4 text-sm">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-base font-semibold">Submission checklist</h2>
      <Button size="sm" variant="outline" loading={query.isFetching} onClick={() => query.refetch()}>Refresh checklist</Button>
    </div>
    {query.isError ? <p role="alert">Could not check the saved manuscript. {query.error.message}</p> : data && <>
      <p>{data.layout} · {data.style.toUpperCase()} · {data.issues.length} items to inspect.
        These checks use saved text and do not certify readiness or institutional compliance.</p>
      <details>
        <summary className="cursor-pointer font-medium">Chapter and section coverage · {data.review
          ? `${data.review.status}${data.review.stale ? " · stale" : ""}` : "not assessed"}</summary>
        <p className="my-2">Latest section-by-section review. Batch counts refer to the reviewed versions.
          {" "}<a className={link} href="#coverage">Inspect or run review</a></p>
        <ul className="max-h-72 divide-y overflow-auto">
          {data.sections.map((s) => <li key={s.id} className="py-1">
            <Link className={link} href={`${base}/write?section=${s.id}`}>{s.title}</Link>
            {" "}· v{s.version} · {s.words} words · {s.coverage} {s.batches > 0 && `(${s.reviewed}/${s.batches})`}
          </li>)}
        </ul>
      </details>
      <p>{data.verified}/{data.references} references have verified metadata. This does not establish claim support.
        {" "}{data.mapped} current claim mappings. Uncited assertions are not systematically checked.</p>
      {[...groups].map((group) => {
        const rows = data.issues.filter((i) => i.group === group);
        return <details key={group}>
          <summary className="cursor-pointer font-medium">{group} ({rows.length})</summary>
          <ul className="max-h-72 list-inside list-disc space-y-1 overflow-auto py-2">
            {rows.map((issue, i) => <li key={i}>
              <Link className={link} href={destination(base, issue)}>{issue.message}</Link>
            </li>)}
          </ul>
        </details>;
      })}
      <details>
        <summary className="cursor-pointer font-medium">Institutional requirements · manual verification</summary>
        <p className="my-1">{data.rules.length ? "Planning rules are not enforced by export. Check the original and final file."
          : "No requirements recorded. A destination is optional."} <Link href={base} className={link}>Review plan</Link></p>
        <ul>{data.rules.map((r, i) => <li key={i}>{r.name}: {r.value} · {r.status}{r.source && ` · ${r.source}`}</li>)}</ul>
      </details>
      <details>
        <summary className="cursor-pointer font-medium">Writing indicators and recorded AI use</summary>
        <p className="my-2">Independent indicators describe writing patterns in specific snapshots, not authorship,
          an AI probability or proof of misconduct. Check the snapshot and exclusions before interpreting results.</p>
        <ul>{data.indicators.map((job) => <li key={job.id}>
          <Link className={link} href={`${base}/assessments?snapshot=${job.snapshot_id}&job=${job.id}`}>
            {job.title}{job.finished_at && ` · ${formatDate(job.finished_at, true)}`}
          </Link>
        </li>)}</ul>
        <Link className={link} href={`${base}/assessments`}>All assessments</Link>
        <p className="mt-2">Separately, inspect <Link className={link} href={`${base}/export#transparency`}>
          recorded AI contributions and disclosure</Link>. Check your destination’s disclosure policy.</p>
      </details>
      <div className="space-y-2 border-t pt-3">
        <h3 className="font-medium">Scientific validity · author or supervisor judgment required</h3>
        {!data.judgment && <p>No scientific review recorded.</p>}
        {data.judgment && <p className="whitespace-pre-wrap">{data.judgment.stale && "Outdated review · "}
          {data.judgment.outcome === "revise" ? "Revision needed" : "Reviewed"} · {formatDate(data.judgment.date, true)}
          {" · "}{data.judgment.reviewer ?? "Reviewer unavailable"}
          {" — "}{data.judgment.note}</p>}
        {canReview && <JudgmentForm key={data.revision} projectId={projectId} revision={data.revision}
          refresh={() => query.refetch()} />}
      </div>
    </>}
  </section>;
}
