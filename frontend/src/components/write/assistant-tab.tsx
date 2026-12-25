"use client";
import { useState } from "react";
import {
  AlertTriangle, Check, FileText, Loader2, Maximize2, Minimize2, RefreshCw, Sparkles, Square, Wand2, X,
} from "lucide-react";
import { toast } from "sonner";
import { useAIDecision } from "@/lib/api/ai";
import type { AIAction, GuidedAction } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ScoreGrid } from "@/components/common/score-card";
import { ManuscriptPreview } from "@/components/editor/manuscript-preview";
import { useSectionEditorContext } from "./workspace-context";
import { useAIStream } from "./use-ai-stream";
import type { EditorSelection } from "./use-section-editor";

const ACTIONS: { action: AIAction; label: string; icon: typeof Sparkles; hint: string; needsText?: boolean }[] = [
  { action: "generate", label: "Generate", icon: Sparkles, hint: "Draft this section from the brief, author notes and library evidence." },
  { action: "regenerate", label: "Regenerate", icon: RefreshCw, hint: "Write a fresh alternative draft." },
  { action: "expand", label: "Expand", icon: Maximize2, hint: "Develop the selection (or section) with more depth.", needsText: true },
  { action: "summarize", label: "Summarize", icon: Minimize2, hint: "Condense the selection (or section).", needsText: true },
  { action: "improve_clarity", label: "Improve clarity", icon: Wand2, hint: "Clarify wording without changing meaning.", needsText: true },
  { action: "refine", label: "Refine", icon: FileText, hint: "Polish flow and academic tone.", needsText: true },
];

const STEP_LABEL: Record<string, string> = {
  starting: "Starting…",
  retrieving_evidence: "Retrieving evidence from your library…",
  generating: "Writing…",
  mapping_citations: "Mapping citations to references…",
};

const GUIDED: { action: GuidedAction; label: string }[] = [
  { action: "brainstorm", label: "Brainstorm" },
  { action: "thesis_statement", label: "Thesis statement" },
  { action: "takeaways", label: "Key takeaways" },
  { action: "structure_notes", label: "Structure notes" },
  { action: "paragraph", label: "Paragraph" },
  { action: "literature_review", label: "Literature review" },
  { action: "introduction", label: "Introduction" },
  { action: "conclusion", label: "Conclusion" },
  { action: "survey_questions", label: "Survey questions" },
];

const SCORE_ORDER = ["overall", "readability", "conciseness", "transitions", "evidence_support", "sentence_variation", "terminology_consistency"];

export function AssistantTab() {
  const ctl = useSectionEditorContext();
  const { section, canEdit } = ctl;
  const { state, start, stop, reset } = useAIStream();
  const decision = useAIDecision(section.project_id);
  const [instructions, setInstructions] = useState("");
  const [survey, setSurvey] = useState(false);
  const [target, setTarget] = useState<{
    action: AIAction; selection: EditorSelection | null; append: boolean; expectedText?: string;
  } | null>(null);
  const [accepting, setAccepting] = useState(false);
  const busy = state.phase === "streaming";
  const hasContent = !!ctl.getText().trim();

  const run = (action: AIAction, needsText?: boolean) => {
    const append = GUIDED.some((item) => item.action === action);
    const sel = needsText || append ? ctl.getSelection() : null;
    const input = sel?.text ?? (action === "takeaways" ? ctl.getText() : null);
    if (needsText && !sel && !hasContent) {
      toast.info("Write or generate some text first, or select a passage.");
      return;
    }
    if ((action === "structure_notes" || action === "takeaways") && !input?.trim() && !section.author_notes?.trim()) {
      toast.info("Select a passage or add author notes in the section brief first.");
      return;
    }
    if (input && input.length > 30000) {
      toast.error("The selection is too long (max 30,000 characters).");
      return;
    }
    setTarget({ action, selection: sel, append, expectedText: append ? ctl.getText() : sel?.text });
    void start(section.id, {
      action, instructions: instructions.trim() || null, selection: input,
      ...(action === "survey_questions" && { survey_relevant: survey }),
    });
  };

  const accept = async () => {
    const p = state.proposal;
    if (!p || !target) return;
    setAccepting(true);
    const isGen = p.action === "generate" || p.action === "regenerate" || (target.append && !hasContent);
    const ok = await ctl.applyAI({
      html: p.html,
      changeSource: isGen ? "ai_generate" : "ai_edit",
      aiLogId: p.ai_log_id,
      append: target.append,
      range: !target.append && target.selection ? { from: target.selection.from, to: target.selection.to } : undefined,
      expectedText: target.expectedText,
      summary: `Accepted AI ${p.action.replaceAll("_", " ")}`,
    });
    setAccepting(false);
    if (ok) {
      toast.success("AI proposal accepted and saved. It is recorded in the transparency report.");
      reset();
      setTarget(null);
    }
  };

  const reject = () => {
    const p = state.proposal;
    if (p?.ai_log_id) decision.mutate({ logId: p.ai_log_id, decision: "rejected" });
    reset();
    setTarget(null);
  };

  const p = state.proposal;
  const replacingWhole = p && !target?.append && !target?.selection;

  return (
    <div className="space-y-4">
      <div>
        <p className="mb-2 text-xs text-muted-foreground">
          Select text in the editor to apply Expand, Summarize, Improve clarity or Refine to just that passage. Nothing is
          saved until you accept.
        </p>
        <div className="grid grid-cols-2 gap-2">
          {ACTIONS.map(({ action, label, icon: Icon, hint, needsText }) => (
            <Button
              key={action}
              variant="outline"
              size="sm"
              className="justify-start"
              title={hint}
              disabled={!canEdit || busy || accepting}
              onClick={() => run(action, needsText)}
            >
              <Icon className="mr-1.5 h-3.5 w-3.5" /> {label}
            </Button>
          ))}
        </div>
      </div>
      <details className="rounded-md border p-3">
        <summary className="cursor-pointer text-sm font-medium">Guided drafting</summary>
        <p className="my-2 text-xs text-muted-foreground">
          Select a passage for context or add notes in the section brief. Accepted drafts are added at the end,
          not over your text. For takeaways, select a passage or use the current section.
        </p>
        <label className="mb-2 flex items-center gap-2 text-xs">
          <input type="checkbox" checked={survey} disabled={!canEdit || busy || accepting}
            onChange={(e) => setSurvey(e.target.checked)} />
          My study uses a survey
        </label>
        <div className="grid grid-cols-2 gap-2">
          {GUIDED.filter(({ action }) => action !== "survey_questions" || survey).map(({ action, label }) => (
            <Button key={action} size="sm" variant="outline" className="h-auto whitespace-normal"
              disabled={!canEdit || busy || accepting} onClick={() => run(action)}>{label}</Button>
          ))}
        </div>
      </details>
      <div className="grid gap-1.5">
        <Label htmlFor="ai-instructions">Instructions (optional)</Label>
        <Textarea
          id="ai-instructions"
          rows={3}
          maxLength={2000}
          value={instructions}
          onChange={(e) => setInstructions(e.target.value)}
          placeholder="e.g. Emphasise the limitations of prior datasets; keep under 300 words."
          disabled={!canEdit}
        />
      </div>

      {state.phase !== "idle" && (
        <div className="space-y-3 rounded-lg border p-3" aria-busy={busy}>
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-medium">
              {busy && <Loader2 className="h-4 w-4 animate-spin text-primary" aria-hidden />}
              <span>
                {busy
                  ? STEP_LABEL[state.step ?? ""] ?? "Working…"
                  : state.phase === "proposal"
                    ? "Proposal ready for review"
                    : state.phase === "stopped"
                      ? "Stopped"
                      : "Generation failed"}
              </span>
              {target && <Badge variant="muted">{target.action.replaceAll("_", " ")}{target.selection ? " · selection" : ""}</Badge>}
            </div>
            {busy ? (
              <Button size="sm" variant="outline" onClick={stop}><Square className="mr-1 h-3 w-3" /> Stop</Button>
            ) : state.phase !== "proposal" ? (
              <Button size="sm" variant="ghost" onClick={() => { reset(); setTarget(null); }}>Dismiss</Button>
            ) : null}
          </div>

          {state.sources.length > 0 && (
            <details className="text-xs">
              <summary className="cursor-pointer text-muted-foreground">{state.sources.length} evidence sources used</summary>
              <ul className="mt-1 space-y-0.5">
                {state.sources.map((s) => (
                  <li key={s.label}><span className="font-mono text-primary">{s.label}</span> {s.title}</li>
                ))}
              </ul>
            </details>
          )}

          {state.phase === "error" && (
            <p role="alert" className="text-sm text-destructive">{state.error}</p>
          )}

          {!p && state.text && (
            <div className="max-h-72 overflow-y-auto whitespace-pre-wrap rounded-md bg-muted/50 p-3 font-serif text-sm" data-testid="stream-output">
              {state.text}
              {busy && <span className="ml-0.5 inline-block h-4 w-1.5 animate-pulse bg-primary align-middle" aria-hidden />}
            </div>
          )}

          {p && (
            <div className="space-y-3">
              <div className="max-h-96 overflow-y-auto rounded-md border bg-background px-3">
                <ManuscriptPreview html={p.html} label="AI proposal" />
              </div>
              <div className="flex flex-wrap gap-1.5 text-xs">
                <Badge variant="secondary">{p.word_count} words</Badge>
                {p.cited_keys.length > 0 && <Badge variant="secondary">{p.cited_keys.length} citations</Badge>}
                {p.placeholders.length > 0 && <Badge variant="warning">{p.placeholders.length} placeholders</Badge>}
              </div>
              {p.placeholders.length > 0 && (
                <div className="rounded-md border border-warning/40 bg-warning/10 p-2 text-xs">
                  <p className="font-medium">Author input needed before submission:</p>
                  <ul className="mt-1 list-disc pl-4">
                    {Array.from(new Set(p.placeholders)).map((ph) => <li key={ph}><mark className="placeholder-mark">{ph}</mark></li>)}
                  </ul>
                </div>
              )}
              {p.invalid_citation_labels.length > 0 && (
                <div role="alert" className="flex gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-2 text-xs">
                  <AlertTriangle className="h-4 w-4 shrink-0 text-destructive" aria-hidden />
                  <span>
                    The model referenced evidence labels that do not exist ({p.invalid_citation_labels.join(", ")}). These
                    were not turned into citations — verify the affected claims.
                  </span>
                </div>
              )}
              {p.quality?.scores && (
                <ScoreGrid scores={p.quality.scores} criteria={p.quality.criteria} order={SCORE_ORDER} />
              )}
              {replacingWhole && hasContent && (
                <p className="text-xs text-muted-foreground">Accepting replaces the current section content (a version is kept in history).</p>
              )}
              {target?.append && <p className="text-xs text-muted-foreground">
                Accepting adds this proposal at the end of the section. Verify all claims and citations first.
              </p>}
              <div className="flex gap-2">
                <Button size="sm" variant="success" onClick={accept} loading={accepting} disabled={!canEdit}>
                  <Check className="mr-1 h-3.5 w-3.5" /> Accept
                </Button>
                <Button size="sm" variant="outline" onClick={reject} disabled={accepting}>
                  <X className="mr-1 h-3.5 w-3.5" /> Reject
                </Button>
              </div>
            </div>
          )}
        </div>
      )}
      <p className="text-xs text-muted-foreground">
        AI suggestions use your local model by default and are logged for the AI-use disclosure.
      </p>
    </div>
  );
}
