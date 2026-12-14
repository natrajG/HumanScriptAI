"use client";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Mail, Trash2, UserPlus } from "lucide-react";
import { toast } from "sonner";
import { useAuthorMutations, useAuthors } from "@/lib/api/projects";
import { authorSchema, toAuthorIn, type AuthorValues } from "@/lib/validation";
import { AUTHOR_ROLES } from "@/lib/options";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { Skeleton } from "@/components/ui/skeleton";
import { Field } from "@/components/common/field";
import { SelectField } from "@/components/common/select-field";
import { ConfirmDialog } from "@/components/common/confirm-dialog";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog";
import { humanize } from "@/lib/utils";

export function AuthorsCard({ projectId, isOwner }: { projectId: string; isOwner: boolean }) {
  const { data, isLoading } = useAuthors(projectId);
  const m = useAuthorMutations(projectId);
  const [open, setOpen] = useState(false);
  const [removeId, setRemoveId] = useState<string | null>(null);
  const form = useForm<AuthorValues>({
    resolver: zodResolver(authorSchema),
    defaultValues: { name: "", email: "", affiliation: "", orcid: "", role: "editor", is_corresponding: false },
  });
  const { errors } = form.formState;
  const submit = form.handleSubmit((v) =>
    m.add.mutate(toAuthorIn(v), {
      onSuccess: () => { toast.success("Author added"); form.reset(); setOpen(false); },
    }),
  );

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <CardTitle className="text-base">Authors</CardTitle>
        {isOwner && (
          <Dialog open={open} onOpenChange={setOpen}>
            <DialogTrigger asChild><Button size="sm" variant="outline"><UserPlus /> Add</Button></DialogTrigger>
            <DialogContent className="max-w-lg">
              <DialogHeader>
                <DialogTitle>Add author</DialogTitle>
                <DialogDescription>Registered users with this email get access with the chosen role.</DialogDescription>
              </DialogHeader>
              <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2" noValidate>
                <Field id="a-name" label="Name" required error={errors.name?.message}><Input {...form.register("name")} /></Field>
                <Field id="a-email" label="Email" error={errors.email?.message}><Input type="email" {...form.register("email")} /></Field>
                <Field id="a-aff" label="Affiliation" error={errors.affiliation?.message}><Input {...form.register("affiliation")} /></Field>
                <Field id="a-orcid" label="ORCID" error={errors.orcid?.message}><Input placeholder="0000-0000-0000-0000" {...form.register("orcid")} /></Field>
                <Controller control={form.control} name="role" render={({ field }) => (
                  <SelectField id="a-role" label="Role" value={field.value} onChange={field.onChange} options={AUTHOR_ROLES} />
                )} />
                <Controller control={form.control} name="is_corresponding" render={({ field }) => (
                  <label className="flex items-end gap-2 pb-2 text-sm">
                    <Checkbox checked={field.value} onCheckedChange={(c) => field.onChange(c === true)} /> Corresponding author
                  </label>
                )} />
                <DialogFooter className="sm:col-span-2">
                  <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
                  <Button type="submit" loading={m.add.isPending}>Add author</Button>
                </DialogFooter>
              </form>
            </DialogContent>
          </Dialog>
        )}
      </CardHeader>
      <CardContent>
        {isLoading && <Skeleton className="h-20" />}
        <ul className="divide-y">
          {data?.map((a) => (
            <li key={a.id} className="flex items-center justify-between gap-2 py-2">
              <div className="min-w-0">
                <p className="flex items-center gap-1.5 truncate text-sm font-medium">
                  {a.name}
                  {a.is_corresponding && <Mail className="h-3.5 w-3.5 text-primary" aria-label="Corresponding author" />}
                </p>
                <p className="truncate text-xs text-muted-foreground">
                  {[a.affiliation, a.email, a.orcid && `ORCID ${a.orcid}`].filter(Boolean).join(" · ") || "—"}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-1">
                <Badge variant={a.role === "owner" ? "default" : "secondary"}>{humanize(a.role)}</Badge>
                {isOwner && a.role !== "owner" && (
                  <Button size="icon-sm" variant="ghost" aria-label={`Remove ${a.name}`} onClick={() => setRemoveId(a.id)}>
                    <Trash2 />
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      </CardContent>
      <ConfirmDialog
        open={!!removeId}
        onOpenChange={(o) => !o && setRemoveId(null)}
        title="Remove author?"
        description="They will lose access to this project."
        destructive
        confirmLabel="Remove"
        loading={m.remove.isPending}
        onConfirm={() => removeId && m.remove.mutate(removeId, { onSuccess: () => setRemoveId(null) })}
      />
    </Card>
  );
}
