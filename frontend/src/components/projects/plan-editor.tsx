"use client";
import { useEffect, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Pencil } from "lucide-react";
import { toast } from "sonner";
import type { ProjectOut } from "@/lib/types";
import { useUpdateProject } from "@/lib/api/projects";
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

const planSchema = z.object({
  title: z.string().trim().min(3, "At least 3 characters").max(500),
  venue: z.string().trim().max(300),
  target_word_count: z.number({ invalid_type_error: "Enter a number" }).int().min(500).max(30000),
  problem_statement: z.string().max(5000),
  objectives: z.array(z.string()),
  research_questions: z.array(z.string()),
  keywords: z.array(z.string()),
  allow_paid_models: z.boolean(),
});
type PlanValues = z.infer<typeof planSchema>;

function defaults(p: ProjectOut): PlanValues {
  return {
    title: p.title,
    venue: p.venue ?? "",
    target_word_count: p.target_word_count,
    problem_statement: p.problem_statement ?? "",
    objectives: p.objectives,
    research_questions: p.research_questions,
    keywords: p.keywords,
    allow_paid_models: p.allow_paid_models,
  };
}

export function PlanEditor({ project }: { project: ProjectOut }) {
  const [open, setOpen] = useState(false);
  const update = useUpdateProject(project.id);
  const form = useForm<PlanValues>({ resolver: zodResolver(planSchema), defaultValues: defaults(project) });
  const { errors } = form.formState;
  useEffect(() => {
    if (open) form.reset(defaults(project));
  }, [open, project, form]);

  const submit = form.handleSubmit((v) =>
    update.mutate(
      { ...v, venue: v.venue || null, problem_statement: v.problem_statement.trim() || null },
      { onSuccess: () => { toast.success("Plan updated"); setOpen(false); } },
    ),
  );

  return (
    <Dialog open={open} onOpenChange={setOpen}>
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
            <Field id="plan-venue" label="Venue" error={errors.venue?.message}><Input {...form.register("venue")} /></Field>
            <Field id="plan-words" label="Target word count" error={errors.target_word_count?.message}>
              <Input type="number" {...form.register("target_word_count", { valueAsNumber: true })} />
            </Field>
          </div>
          <Field id="plan-problem" label="Problem statement" error={errors.problem_statement?.message}>
            <Textarea rows={4} {...form.register("problem_statement")} />
          </Field>
          {(["objectives", "research_questions", "keywords"] as const).map((name) => (
            <div key={name} className="space-y-1.5">
              <Label>{name === "research_questions" ? "Research questions" : name === "objectives" ? "Objectives" : "Keywords"}</Label>
              <Controller control={form.control} name={name} render={({ field }) => (
                <ListInput label={name.replace("_", " ")} mode={name === "keywords" ? "chips" : "list"} value={field.value} onChange={field.onChange} />
              )} />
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
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" loading={update.isPending}>Save</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
