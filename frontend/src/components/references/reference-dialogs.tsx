"use client";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { FileSearch, Plus } from "lucide-react";
import { toast } from "sonner";
import { useReferenceMutations } from "@/lib/api/references";
import { doiSchema, referenceSchema, type DoiValues, type ReferenceValues } from "@/lib/validation";
import { Field } from "@/components/common/field";
import { SelectField } from "@/components/common/select-field";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog";
import type { EntryType } from "@/lib/types";

const ENTRY_TYPES: { value: EntryType; label: string }[] = [
  { value: "article", label: "Journal article" },
  { value: "inproceedings", label: "Conference paper" },
  { value: "book", label: "Book" },
  { value: "misc", label: "Other" },
];

export function AddReferenceDialog({ projectId }: { projectId: string }) {
  const [open, setOpen] = useState(false);
  const { create } = useReferenceMutations(projectId);
  const form = useForm<ReferenceValues>({
    resolver: zodResolver(referenceSchema),
    defaultValues: { title: "", authors: "", year: "", venue: "", volume: "", issue: "", pages: "", publisher: "", doi: "", url: "", entry_type: "article" },
  });
  const { errors } = form.formState;
  const submit = form.handleSubmit((v) => {
    const opt = (s: string) => s.trim() || null;
    create.mutate(
      {
        title: v.title.trim(),
        authors: v.authors.split(";").map((a) => a.trim()).filter(Boolean),
        year: v.year ? Number(v.year) : null,
        venue: opt(v.venue), volume: opt(v.volume), issue: opt(v.issue), pages: opt(v.pages),
        publisher: opt(v.publisher), doi: opt(v.doi), url: opt(v.url), entry_type: v.entry_type,
      },
      {
        onSuccess: (r) => {
          toast.success(`Added ${r.cite_key}`, { description: "Run verification to check it against registries." });
          form.reset();
          setOpen(false);
        },
      },
    );
  });
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button variant="outline"><Plus /> Add manually</Button></DialogTrigger>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Add reference</DialogTitle>
          <DialogDescription>Enter the bibliographic details exactly as published. Manual entries start as “unverified”.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="grid gap-3 sm:grid-cols-6" noValidate>
          <Field id="r-title" label="Title" required error={errors.title?.message} className="sm:col-span-6"><Input {...form.register("title")} /></Field>
          <Field id="r-authors" label="Authors" hint="Separate with semicolons: Smith, J.; Doe, A." error={errors.authors?.message} className="sm:col-span-4"><Input {...form.register("authors")} /></Field>
          <Field id="r-year" label="Year" error={errors.year?.message} className="sm:col-span-2"><Input inputMode="numeric" {...form.register("year")} /></Field>
          <Field id="r-venue" label="Venue / journal" error={errors.venue?.message} className="sm:col-span-4"><Input {...form.register("venue")} /></Field>
          <Controller control={form.control} name="entry_type" render={({ field }) => (
            <SelectField id="r-type" label="Type" value={field.value} onChange={field.onChange} options={ENTRY_TYPES} className="sm:col-span-2" />
          )} />
          <Field id="r-volume" label="Volume" className="sm:col-span-2"><Input {...form.register("volume")} /></Field>
          <Field id="r-issue" label="Issue" className="sm:col-span-2"><Input {...form.register("issue")} /></Field>
          <Field id="r-pages" label="Pages" className="sm:col-span-2"><Input {...form.register("pages")} /></Field>
          <Field id="r-publisher" label="Publisher" className="sm:col-span-6"><Input {...form.register("publisher")} /></Field>
          <Field id="r-doi" label="DOI" error={errors.doi?.message} className="sm:col-span-3"><Input {...form.register("doi")} /></Field>
          <Field id="r-url" label="URL" error={errors.url?.message} className="sm:col-span-3"><Input {...form.register("url")} /></Field>
          <DialogFooter className="sm:col-span-6">
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" loading={create.isPending}>Add reference</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function DoiDialog({ projectId }: { projectId: string }) {
  const [open, setOpen] = useState(false);
  const { fromDoi } = useReferenceMutations(projectId);
  const form = useForm<DoiValues>({ resolver: zodResolver(doiSchema), defaultValues: { doi: "" } });
  const submit = form.handleSubmit(({ doi }) =>
    fromDoi.mutate(doi.trim(), {
      onSuccess: (r) => {
        toast.success(`Imported ${r.cite_key}`, { description: r.title });
        form.reset();
        setOpen(false);
      },
    }),
  );
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button><FileSearch /> Add from DOI</Button></DialogTrigger>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Import from DOI</DialogTitle>
          <DialogDescription>Metadata is fetched from Crossref, so the reference is verified at creation.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-4" noValidate>
          <Field id="doi" label="DOI" error={form.formState.errors.doi?.message}>
            <Input placeholder="10.1145/3442188.3445922" autoFocus {...form.register("doi")} />
          </Field>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" loading={fromDoi.isPending}>Import</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
