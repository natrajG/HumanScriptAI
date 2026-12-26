"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, CheckCircle2, Download, FileText, FileUp, Loader2, RotateCcw, Save, ShieldCheck, Sparkles,
} from "lucide-react";
import { toast } from "sonner";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Textarea } from "@/components/ui/textarea";
import { ApiError, errorMessage } from "@/lib/api-client";
import {
  rewriteApi, type QualityScores, type RewriteFormat, type RewriteJob, type RewriteSection, type SectionQuality,
  profiles, stages, type Intensity, type Language, type Profile, type WritingStyle,
} from "@/lib/api/rewrite";
import { cn, downloadBlob } from "@/lib/utils";
import { HumanizationCheck } from "./humanization-check";

const LAST_JOB_KEY = "hsai-last-rewrite-job";
const STYLES = [
  { value: "normal", label: "Normal", hint: "Plain, conversational wording for everyday readers." },
  { value: "structured", label: "Clear & Structured", hint: "Main points first, with related steps grouped together." },
  { value: "academic", label: "Academic", hint: "Precise terminology and careful distinctions between findings and interpretations." },
] as const;

function words(t: string | null | undefined) {
  return (t ?? "").trim().split(/\s+/).filter(Boolean).length;
}

const SCORE_LABELS: Record<keyof QualityScores, string> = {
  naturalness: "Natural wording",
  voice_match: "Author’s voice and audience",
  clarity: "Clarity",
  flow: "Flow",
  academic_tone: "Academic tone",
  meaning_preserved: "Meaning preserved",
  citation_integrity: "Citations intact",
};

function isRewriteFinished(job: RewriteJob) {
  return job.status === "done";
}

function scoreColor(score: number, threshold: number) {
  return score >= threshold ? "text-success" : score >= threshold - 15 ? "text-warning" : "text-destructive";
}

function modelName(m: string) {
  return m.replace(/^[^:]+:/, "");
}

function sectionText(s: RewriteSection): string {
  if (s.rewritten) return s.rewritten;
  return s.chunks.map((c) => c.rewritten ?? "").filter(Boolean).join("\n\n");
}

function Paragraphs({ text, muted }: { text: string; muted?: boolean }) {
  return (
    <div className={cn("space-y-3 text-sm leading-relaxed", muted && "text-muted-foreground")}>
      {text.split("\n\n").filter((p) => p.trim()).map((p, i) =>
        p.startsWith("### ") ? (
          <p key={i} className="pt-1 font-semibold italic text-foreground">{p.slice(4)}</p>
        ) : (
          <p key={i}>{p}</p>
        ),
      )}
    </div>
  );
}

export function UploadStep({ onCreated }: { onCreated: (job: RewriteJob) => void }) {
  const [file, setFile] = React.useState<File | null>(null);
  const [text, setText] = React.useState("");
  const [mode, setMode] = React.useState<Intensity>("standard");
  const [profile, setProfile] = React.useState<Profile>("auto");
  const [language, setLanguage] = React.useState<Language>("auto");
  const [style, setStyle] = React.useState<WritingStyle>("normal");
  const [busy, setBusy] = React.useState(false);
  const [drag, setDrag] = React.useState(false);
  const inputRef = React.useRef<HTMLInputElement>(null);

  const start = async () => {
    if (!file && !text.trim()) return;
    setBusy(true);
    try {
      onCreated(await rewriteApi.create(file ?? text, mode, style, profile, language));
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">1. Add your text or paper</CardTitle>
        <CardDescription>
          Up to 15,000 words. Editing and review use OpenAI and Groq where configured. Submit only material you may share with these providers.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        {!file && <Textarea aria-label="Paste text" placeholder="Paste your text here or choose a file below"
          disabled={busy} rows={6} value={text} onChange={e => setText(e.target.value)} />}
        {file && <Button variant="outline" disabled={busy} onClick={() => {
          setFile(null);
          if (inputRef.current) inputRef.current.value = "";
        }}>Remove file</Button>}
        <button
          type="button"
          disabled={busy || Boolean(text.trim())}
          onClick={() => inputRef.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDrag(false);
            const f = e.dataTransfer.files?.[0];
            if (f && !text.trim() && !busy) setFile(f);
          }}
          className={cn(
            "flex w-full flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed p-10 text-center transition-colors",
            drag ? "border-primary bg-primary/5" : "border-muted-foreground/25 hover:border-primary/60 hover:bg-muted/40",
          )}
          data-testid="rewrite-dropzone"
        >
          <FileUp className="h-9 w-9 text-primary" />
          {file ? (
            <span className="font-medium">{file.name} <span className="text-muted-foreground">({Math.ceil(file.size / 1024)} KB)</span></span>
          ) : (
            <>
              <span className="font-medium">Drop your paper here or click to choose a file</span>
              <span className="text-xs text-muted-foreground">{text.trim() ? "Clear pasted text to upload" : "Text-based PDF, DOCX, TXT or MD"}</span>
            </>
          )}
        </button>
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,.docx,.txt,.md,application/pdf,text/plain,text/markdown"
          className="hidden"
          data-testid="rewrite-file-input"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        />

        <div className="grid gap-3 sm:grid-cols-2">
          <label className="min-w-0 text-sm font-medium">Writing profile
            <select className="mt-2 w-full rounded-md border bg-background p-2" disabled={busy}
              value={profile} onChange={e => setProfile(e.target.value as Profile)}>
              {Object.entries(profiles).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
            </select>
          </label>
          <label className="text-sm font-medium">Language
            <select className="mt-2 w-full rounded-md border bg-background p-2" disabled={busy}
              value={language} onChange={e => setLanguage(e.target.value as Language)}>
              <option value="auto">Keep original language</option><option value="en">English</option>
              <option value="en-US">English (US)</option><option value="en-GB">English (UK)</option>
            </select>
          </label>
        </div>
        <fieldset disabled={busy}>
          <legend className="mb-2 text-sm font-medium">Writing style</legend>
          <div className="grid gap-3 sm:grid-cols-3">
            {STYLES.map(({ value, label, hint }) => (
              <label key={value} className={cn(
                "cursor-pointer rounded-lg border p-3 text-sm",
                style === value ? "border-primary bg-primary/5 ring-1 ring-primary" : "hover:bg-muted/40",
              )}>
                <input type="radio" name="style" value={value} checked={style === value}
                  onChange={() => setStyle(value)} className="mr-2 accent-primary" />
                <span className="font-medium">{label}</span>
                <span className="mt-1 block text-xs text-muted-foreground">{hint}</span>
              </label>
            ))}
          </div>
        </fieldset>
        <div role="group" aria-label="Editing intensity" className="grid gap-3 sm:grid-cols-3">
          {([
            ["light", "Light editing", "Correct grammar and clarify wording without reorganizing."],
            ["standard", "Standard editing", "Improve sentence construction, readability and paragraph flow."],
            ["full", "Deep editorial revision", "Restructure weak passages and remove redundancy while retaining evidence."],
          ] as const).map(([value, title, desc]) => (
            <button
              key={value}
              type="button"
              disabled={busy}
              aria-pressed={mode === value}
              onClick={() => setMode(value)}
              className={cn(
                "rounded-lg border p-4 text-left transition-colors",
                mode === value ? "border-primary bg-primary/5 ring-1 ring-primary" : "hover:bg-muted/40",
              )}
            >
              <div className="font-medium">{title}</div>
              <div className="mt-1 text-xs text-muted-foreground">{desc}</div>
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <Button size="lg" onClick={start} disabled={!file && !text.trim()} loading={busy} data-testid="rewrite-start">
            <Sparkles className="mr-1.5 h-4 w-4" /> Rewrite my paper
          </Button>
          <span className="text-xs text-muted-foreground">
            Check citations, figures and technical terms against the original before publication.
          </span>
        </div>
      </CardContent>
    </Card>
  );
}

function DownloadBar({ job }: { job: RewriteJob }) {
  const [busy, setBusy] = React.useState<string | null>(null);
  const get = async (format: RewriteFormat, version: "rewritten" | "original" = "rewritten") => {
    setBusy(`${format}-${version}`);
    try {
      const { blob, filename } = await rewriteApi.download(job.id, format, version);
      downloadBlob(blob, filename ?? `paper_${version}.${format}`);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };
  const done = isRewriteFinished(job);
  const copy = async () => {
    try {
      const { blob } = await rewriteApi.download(job.id, "txt");
      await navigator.clipboard.writeText(await blob.text());
      toast.success("Draft copied");
    } catch (error) {
      toast.error(errorMessage(error));
    }
  };
  return (
    <Card className={cn(done && "border-success/50 bg-success/5")}>
      <CardContent className="flex flex-wrap items-center gap-3 py-4">
        <div className="mr-auto">
          <div className="flex items-center gap-2 font-medium">
            {done ? <CheckCircle2 className="h-4 w-4 text-success" /> : <Loader2 className="h-4 w-4 animate-spin" />}
            {done ? (job.changes?.mostly_unchanged || job.sections.some(s => s.kept_original)
              ? "3. Review unchanged passages before downloading" : "3. Your rewritten paper is ready")
              : "Download (available when rewriting finishes)"}
          </div>
          <div className="text-xs text-muted-foreground">Includes title, authors, all sections and your original references.</div>
        </div>
        {done && <Button variant="outline" onClick={copy}>Copy draft</Button>}
        {(["docx", "pdf", "txt"] as const).map((f) => (
          <Button key={f} variant={f === "docx" ? "default" : "outline"} disabled={!done}
            loading={busy === `${f}-rewritten`} onClick={() => get(f)} data-testid={`rewrite-download-${f}`}>
            <Download className="mr-1.5 h-4 w-4" /> {f.toUpperCase()}
          </Button>
        ))}
        <Button variant="ghost" size="sm" onClick={() => get("txt", "original")} loading={busy === "txt-original"}>
          <FileText className="mr-1.5 h-3.5 w-3.5" /> Original text
        </Button>
        {done && <Button asChild variant="outline">
          <Link href={`/assessments?rewrite=${job.id}`}>Assess output</Link>
        </Button>}
        {done && <Button asChild variant="outline">
          <Link href={`/ai-detector?rewrite=${job.id}`}>Check writing patterns</Link>
        </Button>}
        {done && <HumanizationCheck job={job} />}
      </CardContent>
    </Card>
  );
}

function QualityPanel({ job, section }: { job: RewriteJob; section: RewriteSection }) {
  const qc = useQueryClient();
  const [checking, setChecking] = React.useState(false);
  const q: SectionQuality | undefined = section.quality;
  const recheck = async () => {
    setChecking(true);
    try {
      qc.setQueryData(["rewrite-job", job.id], await rewriteApi.validateSection(job.id, section.index));
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setChecking(false);
    }
  };
  if (section.verbatim || section.status !== "done") return null;
  if (!q) {
    return job.status === "validating" ? (
      <div className="flex items-center gap-2 rounded-md border bg-muted/30 p-2 text-xs text-muted-foreground">
        <Loader2 className="h-3.5 w-3.5 animate-spin" /> Waiting for editorial review…
      </div>
    ) : null;
  }
  if (q.status !== "ok") {
    const paused = q.reason === "rate_limit" && q.retry_at;
    const msg = paused ? `Reviewer quota reached. Resume after ${new Date(paused * 1000).toLocaleString()}. ` +
        `${q.completed_windows?.length ?? 0}/${q.total_windows ?? 1} review windows saved.`
      : q.status === "retained" ? "Not scored: this section still contains original wording."
      : q.status === "stale" ? "You edited this section. Re-run the quality check on your version."
      : q.status === "disabled" ? "Quality check is turned off." : "Quality check could not run (reviewer models unavailable).";
    return (
      <div className="flex flex-wrap items-center gap-2 rounded-md border bg-muted/30 p-2 text-xs text-muted-foreground">
        <ShieldCheck className="h-3.5 w-3.5" /> <span className="mr-auto">{msg}</span>
        {q.status !== "disabled" && job.status === "done" && (
          <Button size="sm" variant="outline" onClick={recheck} loading={checking}>
            {paused ? "Resume review" : q.status === "retained" ? "Retry rewrite" : "Re-check"}
          </Button>
        )}
      </div>
    );
  }
  const threshold = q.threshold ?? 72;
  const ok = (q.reviewers ?? []).filter((r) => !r.error);
  const issues = ok.flatMap((r) => (r.issues ?? []).map((t) => ({ who: r.model ?? r.provider, t })));
  if (q.style_issue) issues.unshift({ who: "Writing style", t: q.style_issue });
  const tips = ok.flatMap((r) => (r.suggestions ?? []).map((t) => ({ who: r.model ?? r.provider, t })));
  const overall = section.assessment?.overall_status;
  const passed = q.passed && overall === "passed";
  const label = passed ? "Passed" : overall === "unavailable" || !overall ? "Assessment incomplete"
    : overall === "failed" ? "Evidence check failed" : "Needs review";
  return (
    <details className={cn("rounded-md border p-3 text-sm", passed ? "border-success/40 bg-success/5" : "border-warning/40 bg-warning/5")}
      data-testid={`rewrite-quality-${section.index}`}>
      <summary className="flex cursor-pointer list-none flex-wrap items-center gap-2">
        <ShieldCheck className={cn("h-4 w-4", passed ? "text-success" : "text-warning")} />
        <span className="font-medium">Quality check: <span className={scoreColor(q.score ?? 0, threshold)}>{q.score}/100</span></span>
        <span className="text-xs text-muted-foreground">
          {label} · {q.pass_votes}/{ok.length} reviews approved ·{" "}
          {ok.map((r) => r.model ?? r.provider).join(", ")}
          {ok.some(r => r.same_provider_fallback) && " · OpenAI fallback (different model, same provider)"}
        </span>
        <span className="ml-auto text-xs text-primary">Details</span>
      </summary>
      <div className="mt-3 grid gap-4 md:grid-cols-2">
        <div className="space-y-2">
          {q.scores && (Object.keys(SCORE_LABELS) as (keyof QualityScores)[]).map((k) => {
            const score = q.scores?.[k];
            if (score === undefined) return null;
            return (
              <div key={k} className="space-y-1">
                <div className="flex justify-between text-xs">
                  <span>{SCORE_LABELS[k]}</span>
                  <span className={cn("tabular-nums", scoreColor(score, threshold))}>{score}</span>
                </div>
                <Progress value={score} />
              </div>
            );
          })}
        </div>
        <div className="space-y-3 text-xs">
          {issues.length > 0 && (
            <div>
              <div className="mb-1 font-semibold">Issues found</div>
              <ul className="space-y-1">{issues.map((x, i) => <li key={i}>• {x.t} <span className="text-muted-foreground">({x.who})</span></li>)}</ul>
            </div>
          )}
          {tips.length > 0 && (
            <div>
              <div className="mb-1 font-semibold">Suggestions</div>
              <ul className="space-y-1">{tips.map((x, i) => <li key={i}>• {x.t} <span className="text-muted-foreground">({x.who})</span></li>)}</ul>
            </div>
          )}
          {job.status === "done" && (
            <Button size="sm" variant="outline" onClick={recheck} loading={checking} title="Revises this section to address the issues/suggestions above, then re-scores it.">
              Improve &amp; re-check
            </Button>
          )}
        </div>
      </div>
    </details>
  );
}

function QualitySummary({ job }: { job: RewriteJob }) {
  const vp = job.validation_progress;
  if (job.status === "validating") {
    return (
      <Card><CardContent className="space-y-2 py-4">
        <div className="flex items-center justify-between text-sm">
          <span className="flex items-center gap-2 font-medium"><Loader2 className="h-4 w-4 animate-spin" /> Editorial review…</span>
          {vp && <span className="tabular-nums text-muted-foreground">{vp.done}/{vp.total} sections</span>}
        </div>
        {vp && <Progress value={vp.total ? (vp.done / vp.total) * 100 : 0} />}
        <p className="text-xs text-muted-foreground">Checking wording, voice and meaning. Sections that need work may get one more revision before download.</p>
      </CardContent></Card>
    );
  }
  const s = job.quality;
  if (!s) return null;
  const retained = job.sections.filter(section => section.kept_original).length;
  const editable = job.sections.filter(section => !section.verbatim);
  const complete = editable.filter(section => section.assessment?.overall_status === "passed").length;
  const passed = !retained && complete === editable.length && complete > 0;
  return (
    <Card className={cn(passed ? "border-success/50" : "border-warning/50")} data-testid="rewrite-quality-summary">
      <CardContent className="flex items-center gap-4 py-4">
        <ShieldCheck className={cn("h-8 w-8 shrink-0", passed ? "text-success" : "text-warning")} />
        <div className="min-w-0 flex-1">
          <div className="font-medium">
            Editorial average: <span className={scoreColor(s.score, s.threshold)}>{s.score}/100</span>
            <span className="ml-2 text-sm text-muted-foreground">{complete}/{editable.length} editable sections passed all checks</span>
            {retained > 0 && <span className="ml-2 text-sm"> · {retained} with original text excluded</span>}
          </div>
          <div className="text-xs text-muted-foreground">
            Reviewed by {s.models.map(modelName).join(" + ")} for clarity, flow, wording, meaning
            preserved and citation integrity (pass mark {s.threshold}). This is an editorial quality review, not an
            AI-detection score.
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

export function Changes({ original, draft }: { original: string; draft: string }) {
  const source = original.split(/(\s+)/);
  let cursor = 0;
  const parts: { changed: boolean; text: string }[] = [];
  for (const token of draft.split(/(\s+)/)) {
    const whitespace = !token.trim();
    const match = whitespace ? -1 : source.slice(cursor, cursor + 80).indexOf(token);
    const changed = whitespace ? parts.at(-1)?.changed ?? false : match < 0;
    if (match >= 0) cursor += match + 1;
    const last = parts.at(-1);
    if (last && last.changed === changed) last.text += token;
    else parts.push({ changed, text: token });
  }
  return <div className="whitespace-pre-wrap break-words text-sm leading-relaxed">
    {parts.map((part, i) => part.changed ? <mark key={i}>{part.text}</mark> : part.text)}
  </div>;
}

function SectionCompare({ job, section }: { job: RewriteJob; section: RewriteSection }) {
  const [highlight, setHighlight] = React.useState(false);
  const qc = useQueryClient();
  const [editing, setEditing] = React.useState(false);
  const [draft, setDraft] = React.useState("");
  const [saving, setSaving] = React.useState(false);
  const rewritten = sectionText(section);
  const notes = section.edited || section.auto_revised ? [] : section.chunks.map((c) => c.note).filter((n): n is string => !!n);
  const doneChunks = section.chunks.filter((c) => c.status === "done").length;

  const save = async () => {
    setSaving(true);
    try {
      const updated = await rewriteApi.editSection(job.id, section.index, draft);
      qc.setQueryData(["rewrite-job", job.id], updated);
      setEditing(false);
      toast.success("Section saved");
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card id={`sec-${section.index}`}>
      <CardHeader className="flex flex-row flex-wrap items-center gap-2 space-y-0 pb-3">
        <CardTitle className="mr-auto text-base">{section.heading}</CardTitle>
        <span className="text-xs text-muted-foreground">{words(section.original)} → {words(rewritten) || "…"} words</span>
        {section.verbatim ? (
          <Badge variant="muted">Kept unchanged</Badge>
        ) : section.status === "done" ? (
          <>
            {section.kept_original ? (
              <Badge variant="outline">{section.original === rewritten ? "Original retained" : "Partly rewritten"}</Badge>
            ) : job.changes?.unchanged.includes(section.index) ? (
              <Badge variant="outline">Unchanged</Badge>
            ) : job.changes?.limited.includes(section.index) ? (
              <Badge variant="outline">Limited wording changes</Badge>
            ) : (
              <Badge variant="success">Rewritten{section.edited ? " · edited" : section.auto_revised ? " · revised after review" : ""}</Badge>
            )}
            {section.quality?.status === "ok" && (
              <Badge variant={section.assessment?.overall_status === "passed" ? "success" : "outline"}>
                <ShieldCheck className="mr-1 h-3 w-3" /> {section.quality.score}/100
              </Badge>
            )}
          </>
        ) : section.status === "running" ? (
          <Badge variant="accent"><Loader2 className="mr-1 h-3 w-3 animate-spin" /> {doneChunks}/{section.chunks.length}</Badge>
        ) : (
          <Badge variant="outline">Waiting</Badge>
        )}
        {section.status === "done" && (job.status === "done" || job.status === "error") && !section.verbatim && !editing && (
          <Button size="sm" variant="outline" onClick={() => { setDraft(rewritten); setEditing(true); }}>Edit</Button>
        )}
      </CardHeader>
      <CardContent className="space-y-3">
        {notes.length > 0 && (
          <div className="space-y-1 rounded-md border border-warning/40 bg-warning/10 p-2 text-xs">
            {notes.map((n, i) => (
              <div key={i} className="flex gap-1.5"><AlertTriangle className="h-3.5 w-3.5 shrink-0 text-warning" /> {n}</div>
            ))}
          </div>
        )}
        <QualityPanel job={job} section={section} />
        {section.preservation_issues?.length ? <p role="alert">Original retained: {section.preservation_issues.join(", ")}</p> : null}
        {section.assessment && <details className="rounded-md border p-3 text-sm">
          <summary className="cursor-pointer font-medium">Editorial assessment</summary>
          {section.assessment.overall_status && <p>Overall: {section.assessment.overall_status.replaceAll("_", " ")}</p>}
          {!section.assessment.independent_review && <p>Independent model review unavailable.</p>}
          {Object.entries(section.assessment.integrity ?? {}).map(([name, check]) => (
            <p key={name}>Local {name.replaceAll("_", " ")}: {check.status}
              {check.issues.length > 0 && `: ${check.issues.join("; ")}`}</p>
          ))}
          {section.assessment.structures?.map(item => <details key={item.chunk}>
            <summary>Structural proposal before language editing · Part {item.chunk}</summary>
            {item.reasons.map(reason => <p key={reason}>{reason}</p>)}
            <p className="whitespace-pre-wrap break-words">{item.proposal}</p>
          </details>)}
          <dl className="my-2 grid gap-2 sm:grid-cols-2">
            {Object.entries(section.assessment.dimensions).map(([name, result]) => (
              <div key={name}><dt className="capitalize">{name.replaceAll("_", " ")}</dt>
                <dd className="text-muted-foreground">{result.status.replaceAll("_", " ")}
                  {result.issues.length > 0 && `: ${result.issues.join("; ")}`}</dd></div>
            ))}
          </dl>
          {section.assessment.recommendations.map(t => <p key={t}>{t}</p>)}
        </details>}
        {!editing && rewritten && section.original !== rewritten && <label className="text-sm">
          <input type="checkbox" checked={highlight} onChange={e => setHighlight(e.target.checked)} /> Highlight new wording
        </label>}
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="rounded-md border bg-muted/30 p-4">
            <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Original</div>
            <div className="max-h-[420px] overflow-y-auto pr-2"><Paragraphs text={section.original} muted /></div>
          </div>
          <div className="rounded-md border border-primary/30 bg-primary/[0.03] p-4">
            <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-primary">Current draft</div>
            {editing ? (
              <div className="space-y-2">
                <Textarea value={draft} onChange={(e) => setDraft(e.target.value)} className="min-h-[360px] text-sm" />
                <div className="flex gap-2">
                  <Button size="sm" onClick={save} loading={saving}><Save className="mr-1 h-3.5 w-3.5" /> Save</Button>
                  <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>
                </div>
              </div>
            ) : rewritten ? (
              <div className="max-h-[420px] overflow-y-auto pr-2">{highlight
                ? <Changes original={section.original} draft={rewritten} /> : <Paragraphs text={rewritten} />}</div>
            ) : (
              <div className="flex items-center gap-2 text-sm text-muted-foreground">
                <Loader2 className="h-4 w-4 animate-spin" /> Waiting to be rewritten…
              </div>
            )}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

function JobView({ jobId, onReset }: { jobId: string; onReset: () => void }) {
  const q = useQuery({
    queryKey: ["rewrite-job", jobId],
    queryFn: () => rewriteApi.get(jobId),
    refetchInterval: (query) => {
      const s = query.state.data?.status;
      return s === "done" || s === "error" ? false : 3000;
    },
  });
  const job = q.data;
  const router = useRouter();
  // The saved job may have expired or belong to a previous server.
  const missing = q.error instanceof ApiError && q.error.status === 404;
  React.useEffect(() => {
    if (!missing) return;
    window.localStorage.removeItem(LAST_JOB_KEY);
    toast.info("That rewrite is no longer available. Please upload your document again.", { id: "rewrite-missing" });
    router.replace("/rewrite?new=1");
  }, [missing, router]);
  if (q.isError) {
    return (
      <Card><CardContent className="flex items-center gap-3 py-6">
        <AlertTriangle className="h-5 w-5 text-destructive" />
        <span className="mr-auto">{errorMessage(q.error)}</span>
        <Button variant="outline" onClick={onReset}>Start over</Button>
      </CardContent></Card>
    );
  }
  if (!job) return <div className="flex items-center gap-2 text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" /> Loading…</div>;

  const pct = job.progress.total ? Math.round((job.progress.done / job.progress.total) * 100) : 100;
  const current = job.sections.find((s) => s.status === "running");
  return (
    <div className="space-y-5">
      <Card>
        <CardHeader className="pb-3">
          <div className="flex flex-wrap items-start gap-3">
            <div className="mr-auto min-w-0">
              <CardTitle className="text-lg leading-snug">{job.title}</CardTitle>
              <CardDescription className="mt-1">
                {job.filename} · {job.word_count.toLocaleString()} words · {job.sections.length} sections ·{" "}
                {job.mode === "full" ? "Deep editorial revision" : job.mode === "standard" ? "Standard editing" : "Light editing"}
                {job.analysis && <> · {profiles[job.analysis.profile]}{job.analysis.inferred ? " (inferred)" : ""}</>}
                {job.style && <> · {STYLES.find(({ value }) => value === job.style)?.label}</>}
                {job.models.length > 0 && <> · model {job.models.join(", ")}</>}
                {!!job.fallback_writers?.length && <span className="block">Fallback writer used: {job.fallback_writers.join(", ")}</span>}
                {!!job.unpriced_models?.length && <span className="block">Cost estimate incomplete. Pricing unavailable for {job.unpriced_models.join(", ")}.</span>}
              </CardDescription>
            </div>
            <Button variant="outline" size="sm" onClick={onReset}><RotateCcw className="mr-1.5 h-3.5 w-3.5" /> Rewrite another paper</Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-2">
          <div className="flex items-center justify-between text-sm">
            <span role="status" className="font-medium">
              {isRewriteFinished(job) ? (job.changes?.mostly_unchanged ? "2. Most wording is unchanged" : "2. Rewriting complete") :
               job.status !== "error" && job.stage ? `2. ${stages[job.stage]}…` :
               job.status === "validating" ? "2. Reviewing and refining the draft…" :
               job.status === "error" ? "Rewriting failed" :
               job.status === "queued" ? "2. Queued, starting shortly…" :
               `2. Rewriting${current ? ` "${current.heading}"` : ""}…`}
            </span>
            <span className="tabular-nums text-muted-foreground">{job.progress.done}/{job.progress.total} parts drafted · {pct}%</span>
          </div>
          <Progress value={pct} />
          {job.status === "error" && <p className="text-sm text-destructive">{job.error}</p>}
          {(job.status === "queued" || job.status === "running") && (
            <p className="text-xs text-muted-foreground">
              You can leave this page; rewriting continues in the background and this page resumes where it left off.
            </p>
          )}
        </CardContent>
      </Card>

      {job.changes && (
        <p className="text-sm">
          Editable sections: {job.changes.unchanged.length} unchanged · {job.changes.limited.length} with limited wording changes.
          {" "}This compares wording, not authorship or writing quality.
        </p>
      )}
      <DownloadBar job={job} />
      {job.coverage && <p className="text-sm">Editable sections: {job.coverage.assessed} independently assessed
        {" · "}{job.coverage.retained} fully or partly retained
        {" · "}{job.coverage.unavailable} without independent review</p>}
      <QualitySummary job={job} />

      {job.sections.map((s) => <SectionCompare key={s.index} job={job} section={s} />)}

      {isRewriteFinished(job) && <DownloadBar job={job} />}
      <p className="text-xs text-muted-foreground">
        Read the rewritten text before submitting: you remain the author and are responsible for its accuracy. Follow
        your venue&apos;s policy on disclosing AI-assisted editing.
      </p>
    </div>
  );
}

export function RewritePaperView() {
  const router = useRouter();
  const params = useSearchParams();
  const jobId = params.get("job");

  React.useEffect(() => {
    if (!jobId) {
      const last = window.localStorage.getItem(LAST_JOB_KEY);
      if (last && params.get("new") !== "1") router.replace(`/rewrite?job=${last}`);
    }
  }, [jobId, params, router]);

  const setJob = (job: RewriteJob) => {
    window.localStorage.setItem(LAST_JOB_KEY, job.id);
    router.push(`/rewrite?job=${job.id}`);
  };
  const reset = () => {
    window.localStorage.removeItem(LAST_JOB_KEY);
    router.push("/rewrite?new=1");
  };

  return (
    <PageContainer>
      <PageHeader
        title="Rewrite my paper"
        description="Rewrite for your audience, compare the draft with your original and review any passages that stayed unchanged."
      />
      <div className="space-y-5">
        {jobId ? <JobView jobId={jobId} onReset={reset} /> : <UploadStep onCreated={setJob} />}
      </div>
    </PageContainer>
  );
}
