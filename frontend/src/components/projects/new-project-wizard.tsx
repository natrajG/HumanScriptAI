"use client";
import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Controller, useFieldArray, useForm, type FieldPath } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowLeft, ArrowRight, Check, Cpu, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { useCreateProject } from "@/lib/api/projects";
import { projectsApi } from "@/lib/api/projects";
import { researchApi } from "@/lib/api/research";
import { useTemplates } from "@/lib/api/output";
import { useWorkspaceStore } from "@/stores/workspace";
import { useAuthStore } from "@/stores/auth";
import { projectSchema, projectWordLimit, toAuthorIn, type ProjectFormValues } from "@/lib/validation";
import {
  AUTHOR_ROLES, CITATION_STYLES, FORMALITY, PAPER_TYPES, PARAGRAPH_LENGTH, PERSON, SENTENCE_COMPLEXITY, TECH_DEPTH,
} from "@/lib/options";
import type { ProjectCreate } from "@/lib/types";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { Field } from "@/components/common/field";
import { SelectField } from "@/components/common/select-field";
import { ListInput } from "@/components/common/list-input";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Checkbox } from "@/components/ui/checkbox";
import { Badge } from "@/components/ui/badge";
import { cn, formatNumber, humanize } from "@/lib/utils";

const STEPS: { title: string; description: string; fields: FieldPath<ProjectFormValues>[] }[] = [
  { title: "Project basics", description: "Choose a document type and describe your research.", fields: ["title", "domain", "topic", "venue", "paper_type", "thesis_profile"] },
  { title: "Format", description: "Length, template and citation style.", fields: ["target_word_count", "citation_style", "template"] },
  { title: "Research goals", description: "Objectives, research questions and keywords guide discovery and outlining.", fields: ["objectives", "research_questions", "keywords"] },
  { title: "Authors", description: "You are added as owner automatically. Add co-authors here.", fields: ["authors"] },
  { title: "Voice & AI", description: "How the paper should sound, and which models may be used.", fields: ["voice", "allow_paid_models"] },
  { title: "Review", description: "Check the details, then create the project.", fields: [] },
];

const SOURCE_ACCEPT = ".pdf,.docx,.txt,.md,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain,text/markdown";

function textToParagraphHtml(text: string): string {
  const escaped = text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
  return escaped
    .split(/\n{2,}/)
    .map((block) => block.trim())
    .filter(Boolean)
    .map((block) => `<p>${block.replace(/\n/g, "<br/>")}</p>`)
    .join("");
}

export function NewProjectWizard() {
  const router = useRouter();
  const user = useAuthStore((s) => s.user);
  const setCurrent = useWorkspaceStore((s) => s.setCurrentProject);
  const create = useCreateProject();
  const templates = useTemplates();
  const [step, setStep] = useState(0);
  const [seedText, setSeedText] = useState("");
  const [seedFiles, setSeedFiles] = useState<File[]>([]);
  const sourceInputRef = useRef<HTMLInputElement>(null);

  const form = useForm<ProjectFormValues>({
    resolver: zodResolver(projectSchema),
    mode: "onTouched",
    defaultValues: {
      title: "", domain: "", topic: "", venue: "", paper_type: "conference",
      target_word_count: 6000, citation_style: "ieee", template: "general",
      objectives: [], research_questions: [], keywords: [], authors: [],
      voice: {
        formality: "formal", technical_depth: "intermediate", sentence_complexity: "moderate",
        paragraph_length: "medium", person: "first_plural", writing_style: "", preferred_terms: [],
        avoid_terms: [], style_notes: "",
      },
      allow_paid_models: false,
    },
  });
  const { register, control, formState: { errors }, watch, setValue, trigger } = form;
  const authors = useFieldArray({ control, name: "authors" });
  const values = watch();
  const thesis = values.paper_type === "thesis";
  const wordLimit = projectWordLimit(values.paper_type);
  const selectedTemplate = templates.data?.find((t) => t.key === values.template);

  const next = async () => {
    const ok = await trigger(STEPS[step].fields);
    if (ok) setStep((s) => Math.min(s + 1, STEPS.length - 1));
  };

  const onSubmit = form.handleSubmit(
    async (v) => {
      const body: ProjectCreate = {
        title: v.title.trim(),
        domain: v.domain.trim(),
        topic: v.topic.trim(),
        venue: thesis ? null : v.venue.trim() || null,
        thesis_profile: thesis ? v.thesis_profile : undefined,
        paper_type: v.paper_type,
        target_word_count: v.target_word_count,
        citation_style: v.citation_style,
        template: v.template,
        objectives: v.objectives,
        research_questions: v.research_questions,
        keywords: v.keywords,
        authors: v.authors.map(toAuthorIn),
        voice_profile: {
          ...v.voice,
          writing_style: v.voice.writing_style.trim() || null,
          style_notes: v.voice.style_notes.trim() || null,
        },
        allow_paid_models: v.allow_paid_models,
      };
      const p = await create.mutateAsync(body);
      setCurrent(p.id);

      const txt = seedText.trim();
      if (txt) {
        const sections = await projectsApi.sections(p.id);
        const target = sections.find((s) => s.key === "introduction") ?? sections[0];
        if (target) {
          await projectsApi.updateSection(target.id, {
            content_html: textToParagraphHtml(txt),
            base_version: target.version,
            change_source: "author",
            summary: "Seeded from pasted source text during project creation",
          });
        }
      }

      if (seedFiles.length > 0) {
        const results = await Promise.allSettled(
          seedFiles.map((file) => researchApi.upload(p.id, file, { purpose: "evidence", styleConsent: false })),
        );
        const uploaded = results.filter((r) => r.status === "fulfilled").length;
        const failed = results.length - uploaded;
        if (uploaded > 0) toast.success(`${uploaded} source file${uploaded > 1 ? "s" : ""} uploaded for processing`);
        if (failed > 0) toast.error(`${failed} file${failed > 1 ? "s" : ""} failed to upload`);
      }

      toast.success("Project created", { description: "Next: run literature discovery." });
      router.push(`/projects/${p.id}`);
    },
    (errs) => {
      const idx = STEPS.findIndex((s) => s.fields.some((f) => f.split(".")[0] in errs));
      if (idx >= 0) setStep(idx);
      toast.error("Please fix the highlighted fields");
    },
  );

  return (
    <PageContainer className="max-w-4xl">
      <PageHeader eyebrow="Step 1 of the workflow" title="New paper or thesis" description="Start without a university or publication venue." />
      <ol className="grid grid-cols-3 gap-2 sm:grid-cols-6" aria-label="Wizard progress">
        {STEPS.map((s, i) => (
          <li key={s.title}>
            <button
              type="button"
              onClick={() => i < step && setStep(i)}
              disabled={i > step}
              aria-current={i === step ? "step" : undefined}
              className={cn(
                "flex w-full flex-col gap-1 rounded-md border-t-2 pt-2 text-left text-xs transition-colors disabled:cursor-default",
                i < step && "border-primary text-foreground",
                i === step && "border-primary font-medium text-primary",
                i > step && "border-border text-muted-foreground",
              )}
            >
              <span className="tabular-nums">{i < step ? <Check className="inline h-3 w-3" /> : i + 1}</span>
              <span>{s.title}</span>
            </button>
          </li>
        ))}
      </ol>

      <form onSubmit={(e) => { e.preventDefault(); if (step === STEPS.length - 1) onSubmit(); else next(); }} noValidate>
        <Card>
          <CardHeader>
            <CardTitle>{STEPS[step].title}</CardTitle>
            <CardDescription>{STEPS[step].description}</CardDescription>
          </CardHeader>
          <CardContent className="space-y-5">
            {step === 0 && (
              <>
                <Controller control={control} name="paper_type" render={({ field }) => (
                  <SelectField id="paper_type" label="Document type" value={field.value} options={PAPER_TYPES}
                    onChange={(type) => {
                      if ((type === "thesis") !== thesis) {
                        setValue("template", type === "thesis" ? "thesis" : "general");
                        if (type !== "thesis") form.unregister("thesis_profile");
                      }
                      field.onChange(type);
                    }} />
                )} />
                <Field id="title" label="Working title" required error={errors.title?.message}>
                  <Input {...register("title")} placeholder="e.g. Federated Learning for Privacy-Preserving Clinical NLP" />
                </Field>
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field id="domain" label="Research domain" required error={errors.domain?.message}>
                    <Input {...register("domain")} placeholder="e.g. Machine Learning" />
                  </Field>
                  {thesis ? <Field id="approach" label="Research approach (optional)" error={errors.thesis_profile?.approach?.message}>
                    <Input {...register("thesis_profile.approach")} placeholder="e.g. Archival analysis, mixed methods" />
                  </Field> : <Field id="venue" label="Target venue" error={errors.venue?.message} hint="Conference or journal name (optional)">
                    <Input {...register("venue")} placeholder="e.g. ACL 2026" />
                  </Field>}
                </div>
                <Field id="topic" label="Topic & scope" required error={errors.topic?.message} hint="A few sentences: the problem, your approach and what is new.">
                  <Textarea rows={5} {...register("topic")} />
                </Field>
                <fieldset className="space-y-2 rounded-lg border p-3">
                  <legend className="px-1 text-sm font-medium">Start from your source material (optional)</legend>
                  <p className="text-xs text-muted-foreground">
                    Upload only research evidence here. For a full manuscript, create the project first, then choose Overview &gt; Import draft. Do not upload drafts or formatting guidelines as evidence.
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <Button type="button" variant="outline" onClick={() => sourceInputRef.current?.click()}>
                      <Plus /> Add source files
                    </Button>
                    <input
                      ref={sourceInputRef}
                      type="file"
                      multiple
                      accept={SOURCE_ACCEPT}
                      hidden
                      onChange={(e) => {
                        const files = Array.from(e.target.files ?? []);
                        if (files.length > 0) setSeedFiles((prev) => [...prev, ...files]);
                        e.target.value = "";
                      }}
                    />
                    {seedFiles.length > 0 && (
                      <Button type="button" variant="ghost" onClick={() => setSeedFiles([])}>
                        <Trash2 /> Clear files
                      </Button>
                    )}
                  </div>
                  {seedFiles.length > 0 && (
                    <ul className="space-y-1 text-xs text-muted-foreground">
                      {seedFiles.map((f, i) => <li key={`${f.name}-${i}`}>{f.name}</li>)}
                    </ul>
                  )}
                  <Field id="seed_text" label="Paste an introduction" hint="Optional: this text goes into the initial section only.">
                    <Textarea id="seed_text" rows={6} value={seedText} onChange={(e) => setSeedText(e.target.value)} />
                  </Field>
                </fieldset>
              </>
            )}

            {step === 1 && (
              <>
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field id="target_word_count" label="Target word count" required error={errors.target_word_count?.message} hint={`500 – ${formatNumber(wordLimit)} words${thesis ? " for the whole thesis, not one AI request or review" : ""}`}>
                    <Input type="number" min={500} max={wordLimit} {...register("target_word_count", { valueAsNumber: true })} />
                  </Field>
                  <Controller control={control} name="citation_style" render={({ field }) => (
                    <SelectField id="citation_style" label="Citation style" value={field.value} onChange={field.onChange} options={CITATION_STYLES} />
                  )} />
                </div>
                <fieldset className="space-y-2">
                  <legend className="text-sm font-medium">Document layout</legend>
                  {templates.isLoading && <p className="text-sm text-muted-foreground">Loading templates…</p>}
                  <div className="grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label="Venue template">
                    {templates.data?.filter((t) => (t.key === "thesis") === thesis).map((t) => {
                      const active = values.template === t.key;
                      return (
                        <button
                          type="button"
                          role="radio"
                          aria-checked={active}
                          key={t.key}
                          onClick={() => {
                            setValue("template", t.key, { shouldDirty: true });
                            const style = CITATION_STYLES.find((c) => c.value === t.citation_style);
                            if (style) setValue("citation_style", style.value);
                          }}
                          className={cn(
                            "rounded-lg border p-3 text-left transition-colors hover:border-primary/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                            active && "border-primary bg-primary/5",
                          )}
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-medium">{t.name}</span>
                            {active && <Check className="h-4 w-4 text-primary" />}
                          </div>
                          <p className="mt-1 text-xs text-muted-foreground">
                            {t.columns}-column · {t.citation_style.toUpperCase()} citations
                            {t.abstract_max_words ? ` · abstract ≤ ${t.abstract_max_words} words` : ""}
                          </p>
                        </button>
                      );
                    })}
                  </div>
                  {selectedTemplate?.notes && <p className="text-xs text-muted-foreground">{selectedTemplate.notes}</p>}
                </fieldset>
              </>
            )}

            {step === 2 && (
              <>
                <div className="space-y-1.5">
                  <Label>Objectives</Label>
                  <Controller control={control} name="objectives" render={({ field }) => (
                    <ListInput label="objective" value={field.value} onChange={field.onChange} placeholder="Add an objective and press Enter" />
                  )} />
                </div>
                <div className="space-y-1.5">
                  <Label>Research questions</Label>
                  <Controller control={control} name="research_questions" render={({ field }) => (
                    <ListInput label="research question" value={field.value} onChange={field.onChange} placeholder="RQ1: …" />
                  )} />
                </div>
                <div className="space-y-1.5">
                  <Label>Keywords</Label>
                  <Controller control={control} name="keywords" render={({ field }) => (
                    <ListInput mode="chips" label="keyword" value={field.value} onChange={field.onChange} placeholder="Comma-separated keywords" maxLength={200} />
                  )} />
                  {selectedTemplate?.keywords?.[0] != null && (
                    <p className="text-xs text-muted-foreground">
                      {selectedTemplate.name} expects {selectedTemplate.keywords[0]}–{selectedTemplate.keywords[1] ?? "∞"} keywords.
                    </p>
                  )}
                </div>
              </>
            )}

            {step === 3 && (
              <div className="space-y-3">
                <div className="flex items-center justify-between rounded-lg border bg-secondary/40 p-3 text-sm">
                  <span><strong>{user?.full_name}</strong> <span className="text-muted-foreground">({user?.email})</span></span>
                  <Badge>Owner</Badge>
                </div>
                {authors.fields.map((f, i) => {
                  const e = errors.authors?.[i];
                  return (
                    <fieldset key={f.id} className="space-y-3 rounded-lg border p-3">
                      <legend className="px-1 text-xs font-medium text-muted-foreground">Co-author {i + 1}</legend>
                      <div className="grid gap-3 sm:grid-cols-2">
                        <Field id={`authors.${i}.name`} label="Name" required error={e?.name?.message}>
                          <Input {...register(`authors.${i}.name`)} />
                        </Field>
                        <Field id={`authors.${i}.email`} label="Email" error={e?.email?.message}>
                          <Input type="email" {...register(`authors.${i}.email`)} />
                        </Field>
                        <Field id={`authors.${i}.affiliation`} label="Affiliation" error={e?.affiliation?.message}>
                          <Input {...register(`authors.${i}.affiliation`)} />
                        </Field>
                        <Field id={`authors.${i}.orcid`} label="ORCID" error={e?.orcid?.message}>
                          <Input placeholder="0000-0000-0000-0000" {...register(`authors.${i}.orcid`)} />
                        </Field>
                        <Controller control={control} name={`authors.${i}.role`} render={({ field }) => (
                          <SelectField id={`authors.${i}.role`} label="Role" value={field.value} onChange={field.onChange} options={AUTHOR_ROLES} />
                        )} />
                        <div className="flex items-end justify-between gap-2">
                          <Controller control={control} name={`authors.${i}.is_corresponding`} render={({ field }) => (
                            <label className="flex items-center gap-2 pb-2 text-sm">
                              <Checkbox checked={field.value} onCheckedChange={(c) => field.onChange(c === true)} />
                              Corresponding author
                            </label>
                          )} />
                          <Button type="button" variant="ghost" size="sm" onClick={() => authors.remove(i)} aria-label={`Remove co-author ${i + 1}`}>
                            <Trash2 /> Remove
                          </Button>
                        </div>
                      </div>
                    </fieldset>
                  );
                })}
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => authors.append({ name: "", email: "", affiliation: "", orcid: "", role: "editor", is_corresponding: false })}
                >
                  <Plus /> Add co-author
                </Button>
              </div>
            )}

            {step === 4 && (
              <>
                <div className="grid gap-4 sm:grid-cols-2">
                  {([
                    ["formality", "Formality", FORMALITY],
                    ["technical_depth", "Technical depth", TECH_DEPTH],
                    ["sentence_complexity", "Sentence complexity", SENTENCE_COMPLEXITY],
                    ["paragraph_length", "Paragraph length", PARAGRAPH_LENGTH],
                    ["person", "Narrative person", PERSON],
                  ] as const).map(([name, label, options]) => (
                    <Controller key={name} control={control} name={`voice.${name}`} render={({ field }) => (
                      <SelectField id={`voice.${name}`} label={label} value={field.value as string} onChange={field.onChange} options={options as unknown as { value: string; label: string }[]} />
                    )} />
                  ))}
                  <Field id="voice.writing_style" label="Writing style" error={errors.voice?.writing_style?.message} hint="e.g. concise, empirical, argumentative">
                    <Input {...register("voice.writing_style")} />
                  </Field>
                </div>
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label>Preferred terms</Label>
                    <Controller control={control} name="voice.preferred_terms" render={({ field }) => (
                      <ListInput mode="chips" label="preferred term" value={field.value} onChange={field.onChange} placeholder="e.g. participants" maxLength={200} />
                    )} />
                  </div>
                  <div className="space-y-1.5">
                    <Label>Terms to avoid</Label>
                    <Controller control={control} name="voice.avoid_terms" render={({ field }) => (
                      <ListInput mode="chips" label="term to avoid" value={field.value} onChange={field.onChange} placeholder="e.g. subjects" maxLength={200} />
                    )} />
                  </div>
                </div>
                <Field id="voice.style_notes" label="Style notes" error={errors.voice?.style_notes?.message}>
                  <Textarea rows={3} {...register("voice.style_notes")} placeholder="Anything the writing agents should know about your voice." />
                </Field>
                <div className="rounded-lg border bg-secondary/30 p-4">
                  <div className="flex items-start gap-3">
                    <Cpu className="mt-0.5 h-5 w-5 text-success" aria-hidden />
                    <div className="flex-1 space-y-1">
                      <div className="flex items-center justify-between gap-3">
                        <Label htmlFor="allow_paid_models" className="text-sm font-medium">Allow paid cloud models as fallback</Label>
                        <Controller control={control} name="allow_paid_models" render={({ field }) => (
                          <Switch id="allow_paid_models" checked={field.value} onCheckedChange={field.onChange} />
                        )} />
                      </div>
                      <p className="text-xs text-muted-foreground">
                        By default every agent runs on <strong>local open models via Ollama</strong> — your manuscript never leaves
                        your infrastructure and token cost is $0. Enable this only if you accept that text may be sent to a configured
                        paid provider when local models are unavailable.
                      </p>
                    </div>
                  </div>
                </div>
              </>
            )}

            {step === 5 && (
              <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
                <Summary label="Title">{values.title}</Summary>
                <Summary label="Domain">{values.domain}</Summary>
                {!thesis && <Summary label="Venue">{values.venue || "—"}</Summary>}
                <Summary label="Document type">{humanize(values.paper_type)}</Summary>
                <Summary label="Target length">{formatNumber(values.target_word_count)} words</Summary>
                <Summary label="Template / style">{values.template.toUpperCase()} · {values.citation_style.toUpperCase()}</Summary>
                <Summary label="Objectives">{values.objectives.length}</Summary>
                <Summary label="Research questions">{values.research_questions.length}</Summary>
                <Summary label="Keywords">{values.keywords.join(", ") || "—"}</Summary>
                <Summary label="Co-authors">{values.authors.map((a) => a.name).join(", ") || "—"}</Summary>
                <Summary label="Voice">{humanize(values.voice.formality)}, {values.voice.technical_depth}, {humanize(values.voice.person)}</Summary>
                <Summary label="Models">{values.allow_paid_models ? "Local first, paid fallback allowed" : "Local Ollama only"}</Summary>
                <div className="sm:col-span-2"><Summary label="Topic">{values.topic}</Summary></div>
              </dl>
            )}
          </CardContent>
          <CardFooter className="justify-between border-t pt-6">
            <Button type="button" variant="ghost" onClick={() => setStep((s) => s - 1)} disabled={step === 0}>
              <ArrowLeft /> Back
            </Button>
            {step < STEPS.length - 1 ? (
              <Button type="submit">Continue <ArrowRight /></Button>
            ) : (
              <Button type="submit" loading={create.isPending}><Check /> Create project</Button>
            )}
          </CardFooter>
        </Card>
      </form>
    </PageContainer>
  );
}

function Summary({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="space-y-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="break-words">{children}</dd>
    </div>
  );
}
