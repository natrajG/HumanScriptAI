"use client";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Pencil } from "lucide-react";
import { toast } from "sonner";
import type { ProjectOut } from "@/lib/types";
import { projectWordLimit, thesisProfileSchema } from "@/lib/validation";
import { CITATION_STYLES } from "@/lib/options";
import { SelectField } from "@/components/common/select-field";
import { useUpdateProject } from "@/lib/api/projects";
import { useLiterature } from "@/lib/api/research";
import { SupportingSources } from "@/components/literature/supporting-sources";
import { Field } from "@/components/common/field";
import { ListInput } from "@/components/common/list-input";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog";

const planSchema = (type: string) => z.object({
  title: z.string().trim().min(3, "At least 3 characters").max(500),
  venue: z.string().trim().max(300),
  target_word_count: z.number({ invalid_type_error: "Enter a number" }).int().min(500).max(projectWordLimit(type)),
  thesis_profile: thesisProfileSchema.optional(),
  citation_style: z.enum(["ieee", "apa", "acm", "springer", "elsevier"]).optional(),
  problem_statement: z.string().max(5000),
  objectives: z.array(z.string()),
  research_questions: z.array(z.string()),
  keywords: z.array(z.string()),
  allow_paid_models: z.boolean(),
});
type PlanValues = z.infer<ReturnType<typeof planSchema>>;
const thesisFields = {
  approach: "Research approach", language: "Writing language", degree: "Degree", department: "Department",
  institution: "Institution", supervisors: "Supervisors", submission_date: "Submission date",
} as const;

function defaults(p: ProjectOut): PlanValues {
  return {
    title: p.title,
    venue: p.venue ?? "",
    target_word_count: p.target_word_count,
    thesis_profile: p.thesis_profile ?? undefined,
    citation_style: CITATION_STYLES.find((s) => s.value === p.citation_style)?.value,
    problem_statement: p.problem_statement ?? "",
    objectives: p.objectives,
    research_questions: p.research_questions,
    keywords: p.keywords,
    allow_paid_models: p.allow_paid_models,
  };
}

export function PlanEditor({ project }: { project: ProjectOut }) {
  const [open, setOpen] = useState(false);
  const [base, setBase] = useState(project.updated_at);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [adoptions, setAdoptions] = useState<Record<string, string>>({});
  const hasAccepted = project.research_gaps.some((gap) => gap.status === "accepted");
  const literature = useLiterature(project.id, open && hasAccepted);
  const update = useUpdateProject(project.id);
  const form = useForm<PlanValues>({ resolver: zodResolver(planSchema(project.paper_type)), defaultValues: defaults(project) });
  const { errors } = form.formState;
  const questions = form.watch("research_questions");
  const candidates = hasAccepted ? literature.data?.gaps.filter((g) => g.status === "accepted" && g.available) ?? [] : [];
  const stale = base !== project.updated_at;

  const submit = form.handleSubmit((v) =>
    update.mutate(
      { ...v, plan_base: base,
        question_adoptions: Object.fromEntries(Object.entries(adoptions).filter(([, q]) => v.research_questions.includes(q))),
        venue: v.venue || null, problem_statement: v.problem_statement.trim() || null,
        allow_paid_models: v.allow_paid_models === project.allow_paid_models ? undefined : v.allow_paid_models },
      { onSuccess: () => { toast.success("Plan updated"); setOpen(false); } },
    ),
  );

  return (
    <Dialog open={open} onOpenChange={(next) => {
      if (next) {
        update.reset();
        form.reset(defaults(project));
        setBase(project.updated_at);
        setDrafts({});
        setAdoptions({});
      }
      setOpen(next);
    }}>
      <DialogTrigger asChild>
        <Button variant="outline" size="sm"><Pencil /> Edit plan</Button>
      </DialogTrigger>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Edit research plan</DialogTitle>
          <DialogDescription>The outline and writing agents use these details as context.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-4" noValidate>
          <Field id="plan-title" label="Title" error={errors.title?.message}><Input {...form.register("title")} /></Field>
          <div className="grid gap-4 sm:grid-cols-2">
            {project.paper_type !== "thesis" && <Field id="plan-venue" label="Venue" error={errors.venue?.message}><Input {...form.register("venue")} /></Field>}
            {project.paper_type === "thesis" && <Controller control={form.control} name="citation_style" render={({ field }) => (
              <SelectField id="plan-citation" label="Citation style" value={field.value} onChange={field.onChange} options={CITATION_STYLES} />
            )} />}
            <Field id="plan-words" label="Target word count" error={errors.target_word_count?.message}>
              <Input type="number" {...form.register("target_word_count", { valueAsNumber: true })} />
            </Field>
          </div>
          {project.paper_type === "thesis" && (
            <fieldset className="grid gap-4 sm:grid-cols-2">
              <legend className="mb-2 text-sm font-medium">Thesis details (optional)</legend>
              {(Object.keys(thesisFields) as (keyof typeof thesisFields)[]).map((key) => (
                <Field key={key} id={`plan-${key}`} label={thesisFields[key]} error={errors.thesis_profile?.[key]?.message}>
                  <Input id={`plan-${key}`} {...form.register(`thesis_profile.${key}`)} />
                </Field>
              ))}
            </fieldset>
          )}
          <Field id="plan-problem" label="Problem statement" error={errors.problem_statement?.message}>
            <Textarea rows={4} {...form.register("problem_statement")} />
          </Field>
          {(["objectives", "research_questions", "keywords"] as const).map((name) => (
            <div key={name} className="space-y-1.5">
              <Label>{name === "research_questions" ? "Research questions" : name === "objectives" ? "Objectives" : "Keywords"}</Label>
              <Controller control={form.control} name={name} render={({ field }) => (
                <ListInput label={name.replace("_", " ")} mode={name === "keywords" ? "chips" : "list"} value={field.value} onChange={field.onChange} />
              )} />
              {name === "research_questions" && candidates.map((gap) => {
                if (!gap.id || !gap.question) return null;
                const id = gap.id;
                const draft = drafts[id] ?? gap.question;
                const question = draft.trim();
                const linked = adoptions[id] ?? gap.adopted_question;
                const added = linked && questions.includes(linked);
                return (
                  <div key={id} className="space-y-2 rounded-md border p-3 text-sm">
                    <p>Accepted gap: {gap.hypothesis}</p>
                    <SupportingSources ids={gap.supporting_sources} rows={literature.data?.rows ?? []} />
                    {added ? <p>Linked question: {linked}</p> : <>
                      <Label htmlFor={`question-${id}`}>Candidate question</Label>
                      <Textarea id={`question-${id}`} value={draft} maxLength={500}
                        onChange={(e) => setDrafts({ ...drafts, [id]: e.target.value })} />
                      <Button type="button" size="sm" variant="outline"
                        disabled={stale || !question || question.length > 500 || questions.length >= 30 ||
                          questions.some((q) => q.trim().toLowerCase() === question.toLowerCase())}
                        onClick={() => {
                          form.setValue("research_questions", [...questions, question], { shouldDirty: true });
                          setAdoptions({ ...adoptions, [id]: question });
                        }}>Add question to plan</Button>
                    </>}
                    <p className="text-xs text-muted-foreground">Save to confirm. Run Outline &amp; plan again to review updated guidance.</p>
                  </div>
                );
              })}
            </div>
          ))}
          <div className="flex items-center justify-between rounded-lg border p-3">
            <div>
              <Label htmlFor="plan-paid">Allow paid model fallback</Label>
              <p className="text-xs text-muted-foreground">Off = local Ollama models only ($0, data stays local).</p>
            </div>
            <Controller control={form.control} name="allow_paid_models" render={({ field }) => (
              <Switch id="plan-paid" checked={field.value} onCheckedChange={field.onChange} />
            )} />
          </div>
          {hasAccepted && literature.error && <p role="alert">Could not load candidate questions. {literature.error.message}</p>}
          {update.error && <p role="alert">{update.error.message}</p>}
          {stale && <p role="alert">The project changed. Reopen Edit plan to load the latest version.</p>}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" disabled={stale} loading={update.isPending}>Save</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
