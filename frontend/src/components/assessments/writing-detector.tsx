"use client";

import { Fragment, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Copy, LockKeyhole, ScanText } from "lucide-react";
import { toast } from "sonner";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Textarea } from "@/components/ui/textarea";
import { rewriteApi } from "@/lib/api/rewrite";
import { cn } from "@/lib/utils";
import { analyzeWriting, MAX_WORDS, patterns, reportText, wordTotal, type WritingReport } from "@/lib/writing-patterns";

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast.success("Copied to clipboard");
  } catch {
    toast.error("Clipboard unavailable. Allow clipboard access and try again.");
  }
}

export function WritingDetector() {
  const id = useSearchParams().get("rewrite");
  const valid = !!id && /^[a-f0-9]{32}$/i.test(id);
  const job = useQuery({
    queryKey: ["detector-rewrite", id],
    enabled: valid,
    retry: false,
    queryFn: () => rewriteApi.get(id!),
  });
  const source = job.data?.sections.filter(s => !s.verbatim).map(s => s.rewritten ?? s.original).join("\n\n");
  const loading = valid && job.isPending;
  return (
    <PageContainer>
      <PageHeader title="AI Writing Detector" description="Find patterns in English prose. These patterns occur in both human and AI-assisted writing and cannot establish authorship." />
      {loading ? <p role="status">Loading your draft…</p> : (
        <>
          {id && (!valid || job.isError || !source || job.data?.status !== "done") && (
            <p role="alert">No completed draft is available from this link. Paste your text below.</p>
          )}
          <DetectorPanel key={id} initialText={valid && job.data?.status === "done" ? source : undefined} />
        </>
      )}
    </PageContainer>
  );
}

function inputError(text: string, words: number) {
  if (!words) return "Enter English prose to begin.";
  if (words > MAX_WORDS) return "Shorten the text to 10,000 words or check it in parts.";
  if (text.length > 200_000) return "Shorten the text to 200,000 characters.";
  const letters = text.match(/\p{L}/gu)?.length ?? 0;
  if (!letters || (text.match(/[a-z]/gi)?.length ?? 0) < 0.8 * letters) return "This check supports English prose only.";
  if (!Intl.Segmenter) return "This browser does not support sentence analysis. Use a current browser.";
}

export function DetectorPanel({ initialText = "" }: { initialText?: string }) {
  const [text, setText] = useState(initialText);
  const words = wordTotal(text);
  const problem = inputError(text, words);
  const [report, setReport] = useState<WritingReport | null>(() =>
    initialText && !problem ? analyzeWriting(initialText) : null);
  const [selection, setSelection] = useState<number | null>(null);
  const selected = selection === null ? undefined : report?.sentences[selection];
  const edit = () => { setReport(null); setSelection(null); };
  return (
    <Card className="grid overflow-hidden lg:grid-cols-[1.15fr_1fr]">
      <section className="min-w-0 space-y-4 p-5 md:p-6">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">Your text</h2>
          <Button size="sm" variant="ghost" disabled={!text} onClick={() => { edit(); setText(""); }}>Clear</Button>
        </div>
        {report ? (
          <>
            <div className="max-h-[55vh] min-h-64 overflow-auto whitespace-pre-wrap break-words p-1 leading-8">
              {report.sentences.map((s, i) => {
                const prev = report.sentences[i - 1];
                return (
                  <Fragment key={s.start}>
                    {text.slice(prev ? prev.start + prev.text.length : 0, s.start)}
                    <button type="button" aria-pressed={selection === i}
                      aria-label={`Sentence ${i + 1}, ${s.reasons.size} patterns: ${s.text}`}
                      className={cn("inline rounded-sm text-left [display:inline] [overflow-wrap:anywhere] [white-space:inherit] hover:underline",
                        s.reasons.size === 1 && "bg-amber-100 text-amber-950 dark:bg-amber-900 dark:text-amber-100",
                        s.reasons.size > 1 && "bg-rose-100 text-rose-950 dark:bg-rose-900 dark:text-rose-100",
                        selection === i && "ring-2 ring-primary")}
                      onClick={() => setSelection(i)}>{s.text}</button>
                  </Fragment>
                );
              })}
              {report.sentences.length > 0 && text.slice(report.sentences.at(-1)!.start + report.sentences.at(-1)!.text.length)}
            </div>
            <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
              <span><span className="mr-1 inline-block size-3 rounded-sm bg-amber-300" />One pattern</span>
              <span><span className="mr-1 inline-block size-3 rounded-sm bg-rose-300" />Multiple patterns</span>
              Select a sentence for details.
            </div>
          </>
        ) : (
          <Textarea aria-label="Your text" value={text} onChange={e => setText(e.target.value)}
            spellCheck={false} placeholder="Paste a paragraph or a full draft here…" className="min-h-80 leading-7" />
        )}
        <div className="flex flex-wrap items-center gap-2 border-t pt-4">
          <span className="mr-auto text-sm tabular-nums text-muted-foreground">{words.toLocaleString()} / 10,000 words</span>
          {report ? (
            <>
              <Button variant="outline" onClick={() => copy(text)}><Copy />Copy text</Button>
              <Button onClick={edit}>Edit</Button>
            </>
          ) : (
            <Button disabled={!!problem} onClick={() => setReport(analyzeWriting(text))}><ScanText />Check text</Button>
          )}
        </div>
        {text && problem && <p role="alert" className="text-sm text-destructive">{problem}</p>}
      </section>
      <section className="min-w-0 space-y-5 border-t bg-muted/20 p-5 md:p-6 lg:border-l lg:border-t-0">
        <h2 className="font-semibold">Writing patterns</h2>
        {!report ? (
          <div className="space-y-4 py-6 text-sm">
            <ScanText className="size-10 text-primary" />
            <p>See which sentences share wording, follow a similar rhythm or use stock expressions.</p>
            <ul className="grid gap-2 text-muted-foreground sm:grid-cols-2">
              {Object.values(patterns).map(label => <li key={label}>{label}</li>)}
            </ul>
          </div>
        ) : (
          <>
            <div role="status" className="space-y-3 rounded-xl border bg-card p-4">
              <div className="flex items-center gap-4">
                <strong className="text-4xl tracking-tight text-primary">{report.percent}%</strong>
                <span className="text-sm">{report.flagged} of {report.sentences.length} sentences flagged</span>
              </div>
              <Progress value={report.percent} aria-label="Percentage of sentences flagged" />
              <p className="text-xs text-muted-foreground">Each sentence counts once. This is not an AI probability.</p>
            </div>
            {words < 200 && <p className="text-sm">Short sample: a single sentence can shift the percentage considerably.</p>}
            {report.flagged ? (
              <div className="flex flex-wrap gap-2">
                {Array.from(report.counts, ([key, n]) => (
                  <span key={key} className="rounded-full border bg-card px-3 py-1 text-xs">{patterns[key]} · {n}</span>
                ))}
              </div>
            ) : <p className="text-sm">None of the six patterns matched. This does not prove human authorship.</p>}
            {selected && selection !== null && (
              <div aria-live="polite" className="space-y-3 rounded-lg border bg-card p-4 text-sm">
                <h3 className="font-semibold">Sentence {selection + 1}</h3>
                {!selected.reasons.size && <p>No matching patterns.</p>}
                {Array.from(selected.reasons, ([key, explanation]) => (
                  <div key={key} className="break-words"><strong>{patterns[key]}</strong><p>{explanation}</p></div>
                ))}
              </div>
            )}
            <Button variant="outline" onClick={() => copy(reportText(report))}><Copy />Copy report</Button>
          </>
        )}
        <p className="flex gap-2 border-t pt-4 text-xs text-muted-foreground">
          <LockKeyhole className="size-4 shrink-0" />Analysis runs in this browser. Pasted text is not uploaded or saved by this tool.
        </p>
      </section>
    </Card>
  );
}
