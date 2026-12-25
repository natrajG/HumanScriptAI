"use client";
import { useRef, useState } from "react";
import { AlertTriangle, Check, Copy, ShieldCheck, Wand2, X } from "lucide-react";
import { toast } from "sonner";
import { useAIDecision, useExtractRefineText, useRefine } from "@/lib/api/ai";
import type { RefineGoal, RefineOut } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { DiffView } from "@/components/common/diff-view";
import { ScoreGrid } from "@/components/common/score-card";
import { citeTextToHtml } from "@/components/editor/text-convert";
import { useSectionEditorContext } from "./workspace-context";
import type { EditorSelection } from "./use-section-editor";

export const REFINE_GOALS: { value: RefineGoal; label: string; hint: string }[] = [
  { value: "clarity", label: "Clarity", hint: "Unambiguous, precise wording" },
  { value: "concision", label: "Concision", hint: "Remove redundancy and filler" },
  { value: "flow", label: "Flow", hint: "Logical transitions between ideas" },
  { value: "sentence_variety", label: "Sentence variety", hint: "Vary length and structure for readability" },
  { value: "voice", label: "Author voice", hint: "Match the project's voice profile" },
  { value: "terminology", label: "Terminology", hint: "Consistent technical terms" },
];

const COMPARE = ["overall", "readability", "conciseness", "sentence_variation", "transitions", "lexical_diversity", "repetition", "voice_consistency"];

const PRESETS: { label: string; goals: RefineGoal[]; instruction: string }[] = [
  { label: "Fluency", goals: ["flow", "sentence_variety"], instruction: "Smooth transitions and sentence rhythm." },
  { label: "Academic tone", goals: ["voice", "terminology"], instruction: "Use a precise academic register without strengthening claims." },
  { label: "Simplify", goals: ["clarity", "terminology"], instruction: "Simplify sentence structure, retaining technical terms and qualifications." },
  { label: "Trim", goals: ["concision"], instruction: "Remove repetition, not evidence, caveats or necessary detail." },
];

function wordCount(text: string): number {
  const t = text.trim();
  return t ? t.split(/\s+/).length : 0;
}

export function RefinerTab() {
  const ctl = useSectionEditorContext();
  const { section, canEdit } = ctl;
  const refine = useRefine();
  const decision = useAIDecision(section.project_id);
  const extractRefineText = useExtractRefineText();
  const uploadRef = useRef<HTMLInputElement>(null);
  const [goals, setGoals] = useState<RefineGoal[]>(["clarity", "flow", "sentence_variety"]);
  const [preset, setPreset] = useState<typeof PRESETS[number] | null>(null);
  const [instructions, setInstructions] = useState("");
  const [mode, setMode] = useState<"editor" | "paste">("editor");
  const [pastedText, setPastedText] = useState("");
  const [result, setResult] = useState<{ out: RefineOut; selection: EditorSelection | null; expectedText: string } | null>(null);
  const [accepting, setAccepting] = useState(false);

  const runRefine = () => {
    const selection = ctl.getSelection();
    const text = mode === "paste" ? pastedText : (selection?.text ?? ctl.getText());
    if (text.trim().length < 20) {
      toast.info(mode === "paste" ? "Paste at least 20 characters to continue." : "Select (or write) at least 20 characters to refine.");
      return;
    }
    if (text.length > 20000) {
      toast.error("Text is too long for the refiner (max 20,000 characters). Select a shorter passage.");
      return;
    }
    if (!goals.length) {
      toast.info("Choose at least one goal.");
      return;
    }
    const prompt = [preset?.instruction, instructions.trim()].filter(Boolean).join("\n");
    if (prompt.length > 1000) {
      toast.error("Shorten your instructions to fit the 1,000 character limit including the preset.");
      return;
    }
    const expectedText = selection?.text ?? ctl.getText();
    refine.mutate(
      { text, project_id: section.project_id, goals, instructions: prompt || null },
      { onSuccess: (out) => setResult({ out, selection, expectedText }) },
    );
  };

  const accept = async () => {
    if (!result) return;
    setAccepting(true);
    const ok = await ctl.applyAI({
      html: citeTextToHtml(result.out.revised),
      changeSource: "ai_edit",
      aiLogId: result.out.ai_log_id,
      range: result.selection ? { from: result.selection.from, to: result.selection.to } : undefined,
      expectedText: result.expectedText,
      summary: "Accepted Academic Refiner revision",
    });
    setAccepting(false);
    if (ok) {
      toast.success("Revision applied and saved.");
      setResult(null);
    }
  };

  const reject = () => {
    if (result) decision.mutate({ logId: result.out.ai_log_id, decision: "rejected" });
    setResult(null);
  };

  return (
    <div className="space-y-4">
      <div className="flex gap-2 rounded-md border bg-muted/30 p-2 text-xs text-muted-foreground">
        <ShieldCheck className="h-4 w-4 shrink-0 text-primary" aria-hidden />
        <p>
          The Academic Refiner improves clarity, flow and concision while preserving your meaning, numbers and
          citations. Every revision is shown as a diff, measured, and logged for AI-use disclosure.
        </p>
      </div>
      <div className="grid grid-cols-2 gap-2" role="group" aria-label="Editing presets">
        {PRESETS.map((item) => (
          <Button key={item.label} type="button" size="sm" variant={preset === item ? "default" : "outline"}
            aria-pressed={preset === item} title={item.instruction}
            onClick={() => { setPreset(item); setGoals(item.goals); }}>
            {item.label}
          </Button>
        ))}
      </div>
      <fieldset>
        <legend className="mb-2 text-sm font-medium">Goals</legend>
        <div className="grid grid-cols-2 gap-2">
          {REFINE_GOALS.map((g) => {
            const id = `goal-${g.value}`;
            return (
              <div key={g.value} className="flex items-start gap-2">
                <Checkbox
                  id={id}
                  checked={goals.includes(g.value)}
                  onCheckedChange={(c) => {
                    setPreset(null);
                    setGoals((prev) => c ? [...prev, g.value] : prev.filter((x) => x !== g.value));
                  }}
                />
                <Label htmlFor={id} className="text-sm font-normal leading-tight" title={g.hint}>{g.label}</Label>
              </div>
            );
          })}
        </div>
      </fieldset>
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">Input mode</legend>
            <div className="grid grid-cols-2 gap-2">
              <Button type="button" variant={mode === "editor" ? "default" : "outline"} onClick={() => setMode("editor")}>
                Use editor text
              </Button>
              <Button type="button" variant={mode === "paste" ? "default" : "outline"} onClick={() => setMode("paste")}>
                Paste text
              </Button>
            </div>
          </fieldset>
          {mode === "paste" && (
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5 rounded-lg border p-3">
                <div className="flex items-center justify-between">
                  <Label htmlFor="pasted-text">Input text</Label>
                  <span className="text-xs text-muted-foreground">{wordCount(pastedText)}/1200 words</span>
                </div>
                <Textarea
                  id="pasted-text"
                  rows={12}
                  maxLength={20000}
                  value={pastedText}
                  onChange={(e) => setPastedText(e.target.value)}
                  placeholder="Paste your paragraph here…"
                />
                <div className="flex gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={async () => {
                      try {
                        const txt = await navigator.clipboard.readText();
                        setPastedText((prev) => (prev ? `${prev}\n${txt}` : txt));
                      } catch {
                        toast.error("Clipboard access was blocked by the browser.");
                      }
                    }}
                  >
                    Paste text
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    loading={extractRefineText.isPending}
                    onClick={() => uploadRef.current?.click()}
                  >
                    Upload file
                  </Button>
                  <input
                    ref={uploadRef}
                    type="file"
                    hidden
                    accept=".pdf,.txt,.md,application/pdf,text/plain,text/markdown"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      e.currentTarget.value = "";
                      if (!f) return;
                      extractRefineText.mutate(f, {
                        onSuccess: (res) => {
                          setPastedText(res.text);
                          toast.success(`Loaded text from ${res.filename}`);
                          if (res.truncated) toast.info("File is long; loaded the first 20,000 characters.");
                        },
                        onError: (err) => toast.error(err instanceof Error ? err.message : "Unable to extract text from file"),
                      });
                    }}
                  />
                  <Button type="button" variant="ghost" size="sm" onClick={() => setPastedText("")}>
                    Clear
                  </Button>
                </div>
              </div>
              <div className="space-y-1.5 rounded-lg border p-3">
                <div className="flex items-center justify-between">
                  <Label htmlFor="humanized-text">Human output</Label>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    disabled={!result?.out.revised}
                    onClick={async () => {
                      if (!result?.out.revised) return;
                      await navigator.clipboard.writeText(result.out.revised);
                      toast.success("Humanized output copied.");
                    }}
                  >
                    <Copy className="mr-1 h-3.5 w-3.5" /> Copy
                  </Button>
                </div>
                <Textarea
                  id="humanized-text"
                  rows={12}
                  readOnly
                  value={result?.out.revised ?? ""}
                  placeholder="Your humanized output will appear here…"
                />
              </div>
            </div>
          )}
          <div className="grid gap-1.5">
            <Label htmlFor="refine-instructions">Instructions (optional)</Label>
            <Textarea id="refine-instructions" rows={2} maxLength={1000} value={instructions} onChange={(e) => setInstructions(e.target.value)} />
          </div>
          <Button onClick={runRefine} loading={refine.isPending} disabled={!canEdit} className="w-full">
            <Wand2 className="mr-1.5 h-4 w-4" /> {mode === "paste" ? "Humanize pasted text" : `Refine ${ctl.getSelection() ? "selection" : "section"}`}
          </Button>
          <p className="text-xs text-muted-foreground">
            {mode === "paste"
              ? "Paste mode rewrites plain text and lets you apply it into the current section after review."
              : "Uses the current selection, or the whole section if nothing is selected. Rich formatting may be simplified to paragraphs and lists."}
          </p>

      {result && (
        <div className="space-y-3 rounded-lg border p-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold">Proposed revision</h3>
            <Badge variant="muted">{result.out.model}</Badge>
          </div>
          {result.out.warnings.length > 0 && (
            <div role="alert" className="space-y-1 rounded-md border border-warning/40 bg-warning/10 p-2 text-xs">
              {result.out.warnings.map((w) => (
                <p key={w} className="flex gap-1.5"><AlertTriangle className="h-3.5 w-3.5 shrink-0 text-warning" aria-hidden />{w}</p>
              ))}
            </div>
          )}
          {result.out.assessment && <details className="text-sm">
            <summary>Local evidence checks · No independent review</summary>
            {Object.entries(result.out.assessment.integrity ?? {}).map(([name, check]) => (
              <p key={name}>{name.replaceAll("_", " ")}: {check.status}
                {check.issues.length > 0 && `: ${check.issues.join("; ")}`}</p>
            ))}
          </details>}
          {result.out.assessment?.structure.changed && <details className="text-sm">
            <summary>Structural proposal before language editing</summary>
            {result.out.assessment.structure.reasons.map(reason => <p key={reason}>{reason}</p>)}
            <p className="whitespace-pre-wrap">{result.out.assessment.structure.proposal}</p>
          </details>}
          <DiffView diff={result.out.diff} className="max-h-80 overflow-y-auto" />
          <div>
            <h4 className="mb-2 text-xs font-medium text-muted-foreground">After (change vs before)</h4>
            <ScoreGrid scores={result.out.after.scores} previous={result.out.before.scores} order={COMPARE} />
          </div>
          <div className="flex gap-2">
            <Button size="sm" variant="success" onClick={accept} loading={accepting} disabled={!canEdit || result.out.retained}>
              <Check className="mr-1 h-3.5 w-3.5" /> Accept
            </Button>
            <Button size="sm" variant="outline" onClick={reject} disabled={accepting}>
              <X className="mr-1 h-3.5 w-3.5" /> Reject
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
