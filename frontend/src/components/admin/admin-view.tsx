"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ShieldCheck, Users, FolderKanban, Cpu, CreditCard } from "lucide-react";
import { toast } from "sonner";
import { useMe } from "@/lib/api/auth";
import {
  useAdminPricing, useAdminStats, useAdminUpdateUser, useAdminUsers,
  useBillingSummary, useGrantSubscription, useLLMProviders, useUpsertPricing,
} from "@/lib/api/output";
import { errorMessage } from "@/lib/api-client";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { ErrorState } from "@/components/common/empty-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatDate, formatNumber, formatUsd, humanize } from "@/lib/utils";

export function AdminView() {
  const router = useRouter();
  const { data: me, isLoading: meLoading } = useMe();
  const isAdmin = me?.role === "admin";
  useEffect(() => {
    if (!meLoading && me && !isAdmin) {
      router.replace("/dashboard");
    }
  }, [meLoading, me, isAdmin, router]);
  const stats = useAdminStats(isAdmin);
  const users = useAdminUsers(isAdmin);
  const pricing = useAdminPricing();
  const upsertPricing = useUpsertPricing();
  const grant = useGrantSubscription();
  const updateUser = useAdminUpdateUser();
  const providers = useLLMProviders();
  const billing = useBillingSummary();

  const [query, setQuery] = useState("");
  const [grantEmail, setGrantEmail] = useState("");
  const [grantPlan, setGrantPlan] = useState("pro");
  const [grantStatus, setGrantStatus] = useState("active");

  if (meLoading || (me && !isAdmin)) {
    return <PageContainer><Skeleton className="h-12 w-64" /><Skeleton className="h-64" /></PageContainer>;
  }
  if (!isAdmin) {
    return null;
  }

  const totalCalls = stats.data?.llm.reduce((n, r) => n + r.calls, 0) ?? 0;
  const totalCost = stats.data?.llm.reduce((n, r) => n + r.cost_usd, 0) ?? 0;
  const filteredUsers = (users.data ?? []).filter((u) => {
    const q = query.trim().toLowerCase();
    return !q || u.email.toLowerCase().includes(q) || u.full_name.toLowerCase().includes(q);
  });

  return (
    <PageContainer className="max-w-6xl space-y-6">
      <PageHeader
        eyebrow="Administration"
        title="Admin Console"
        description="Manage users, free/paid subscriptions, pricing plans, AI providers, and payment gateway status."
      />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardHeader className="pb-2"><CardTitle className="flex items-center gap-2 text-sm text-muted-foreground"><Users className="h-4 w-4" /> Users</CardTitle></CardHeader>
          <CardContent className="text-2xl font-semibold tabular-nums">{stats.data ? formatNumber(stats.data.users) : "—"}</CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2"><CardTitle className="flex items-center gap-2 text-sm text-muted-foreground"><FolderKanban className="h-4 w-4" /> Projects</CardTitle></CardHeader>
          <CardContent className="text-2xl font-semibold tabular-nums">{stats.data ? formatNumber(stats.data.projects) : "—"}</CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2"><CardTitle className="flex items-center gap-2 text-sm text-muted-foreground"><Cpu className="h-4 w-4" /> LLM Calls</CardTitle></CardHeader>
          <CardContent className="text-2xl font-semibold tabular-nums">{formatNumber(totalCalls)}</CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2"><CardTitle className="flex items-center gap-2 text-sm text-muted-foreground"><CreditCard className="h-4 w-4" /> LLM Cost</CardTitle></CardHeader>
          <CardContent className="text-2xl font-semibold tabular-nums">{formatUsd(totalCost)}</CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
          <div>
            <CardTitle className="text-base">Users &amp; Subscriptions</CardTitle>
            <CardDescription>Grant free or paid plans, change statuses, or enable/disable user accounts.</CardDescription>
          </div>
          <Input
            placeholder="Filter by email or name…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="w-64"
          />
        </CardHeader>
        <CardContent className="space-y-4">
          <form
            className="flex flex-wrap items-end gap-2 rounded-lg border bg-muted/20 p-3"
            onSubmit={(e) => {
              e.preventDefault();
              if (!grantEmail.trim()) return;
              grant.mutate(
                { email: grantEmail.trim(), plan_key: grantPlan, status: grantStatus, trial_days: grantStatus === "trialing" ? 14 : null },
                {
                  onSuccess: (res) => { toast.success(`Granted ${res.plan} (${res.status}) to ${res.email}`); setGrantEmail(""); },
                  onError: (err) => toast.error(errorMessage(err)),
                },
              );
            }}
          >
            <label className="grid min-w-[14rem] flex-1 gap-1 text-xs font-medium">
              User email
              <Input type="email" value={grantEmail} onChange={(e) => setGrantEmail(e.target.value)} placeholder="user@example.com" required />
            </label>
            <label className="grid gap-1 text-xs font-medium">
              Plan
              <select className="h-9 rounded-md border bg-background px-2.5 text-sm" value={grantPlan} onChange={(e) => setGrantPlan(e.target.value)}>
                <option value="free">Free</option>
                <option value="basic">Basic</option>
                <option value="pro">Pro</option>
                <option value="advanced">Advanced</option>
              </select>
            </label>
            <label className="grid gap-1 text-xs font-medium">
              Status
              <select className="h-9 rounded-md border bg-background px-2.5 text-sm" value={grantStatus} onChange={(e) => setGrantStatus(e.target.value)}>
                <option value="active">Active</option>
                <option value="trialing">Trialing (14d)</option>
                <option value="expired">Expired</option>
              </select>
            </label>
            <Button type="submit" size="sm" loading={grant.isPending}>Grant subscription</Button>
          </form>

          {users.isLoading ? <Skeleton className="h-40" /> : users.error ? <ErrorState error={users.error} onRetry={() => users.refetch()} /> : (
            <div className="overflow-x-auto rounded-md border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>User</TableHead>
                    <TableHead>Role</TableHead>
                    <TableHead>Plan</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Trial Ends</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {filteredUsers.map((u) => (
                    <TableRow key={u.id}>
                      <TableCell>
                        <div className="font-medium">{u.full_name}</div>
                        <div className="text-xs text-muted-foreground">{u.email}</div>
                      </TableCell>
                      <TableCell><Badge variant={u.role === "admin" ? "default" : "secondary"}>{u.role}</Badge></TableCell>
                      <TableCell className="capitalize">{u.plan}</TableCell>
                      <TableCell>
                        <Badge variant={u.subscription_status === "active" ? "success" : u.subscription_status === "expired" ? "destructive" : "outline"}>
                          {humanize(u.subscription_status)}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-xs text-muted-foreground">{u.trial_ends_at ? formatDate(u.trial_ends_at) : "—"}</TableCell>
                      <TableCell className="text-right">
                        <div className="inline-flex flex-wrap justify-end gap-1.5">
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => grant.mutate(
                              { email: u.email, plan_key: "pro", status: "active" },
                              { onSuccess: () => toast.success(`Activated Pro for ${u.email}`), onError: (e) => toast.error(errorMessage(e)) },
                            )}
                          >
                            Grant Pro
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => grant.mutate(
                              { email: u.email, plan_key: "free", status: "active" },
                              { onSuccess: () => toast.success(`Activated Free for ${u.email}`), onError: (e) => toast.error(errorMessage(e)) },
                            )}
                          >
                            Grant Free
                          </Button>
                          {u.id !== me.id && (
                            <Button
                              size="sm"
                              variant={u.is_active ? "ghost" : "secondary"}
                              onClick={() => updateUser.mutate(
                                { userId: u.id, body: { is_active: !u.is_active } },
                                { onSuccess: () => toast.success(`${u.email} ${u.is_active ? "disabled" : "enabled"}`), onError: (e) => toast.error(errorMessage(e)) },
                              )}
                            >
                              {u.is_active ? "Disable" : "Enable"}
                            </Button>
                          )}
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Pricing Plans Configuration</CardTitle>
            <CardDescription>Edit plan prices (USD), monthly/input word limits, and features.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {pricing.isLoading ? <Skeleton className="h-44" /> : pricing.error ? <ErrorState error={pricing.error} onRetry={() => pricing.refetch()} /> : (
              (pricing.data ?? []).map((p) => (
                <form
                  key={p.id}
                  className="grid gap-2 rounded-lg border p-3"
                  onSubmit={(e) => {
                    e.preventDefault();
                    const fd = new FormData(e.currentTarget);
                    upsertPricing.mutate({
                      plan_key: String(fd.get("plan_key")),
                      name: String(fd.get("name")),
                      description: String(fd.get("description") || ""),
                      currency: "USD",
                      monthly_price_usd: Number(fd.get("monthly_price_usd") || 0),
                      yearly_price_usd: Number(fd.get("yearly_price_usd") || 0),
                      monthly_word_limit: Number(fd.get("monthly_word_limit") || 0),
                      per_input_word_limit: Number(fd.get("per_input_word_limit") || 0),
                      features: String(fd.get("features") || "").split("\n").map((x) => x.trim()).filter(Boolean),
                      is_active: (fd.get("is_active") || "") === "on",
                      sort_order: Number(fd.get("sort_order") || 0),
                    }, { onSuccess: () => toast.success(`${p.name} updated`), onError: (err) => toast.error(errorMessage(err)) });
                  }}
                >
                  <div className="grid gap-2 sm:grid-cols-2">
                    <Input name="plan_key" defaultValue={p.plan_key} readOnly />
                    <Input name="name" defaultValue={p.name} required />
                  </div>
                  <Input name="description" defaultValue={p.description ?? ""} placeholder="Description" />
                  <div className="grid gap-2 sm:grid-cols-3">
                    <Input name="monthly_price_usd" type="number" step="0.01" min={0} defaultValue={p.monthly_price_usd} required />
                    <Input name="yearly_price_usd" type="number" step="0.01" min={0} defaultValue={p.yearly_price_usd ?? 0} />
                    <Input name="sort_order" type="number" min={0} defaultValue={p.sort_order} required />
                  </div>
                  <div className="grid gap-2 sm:grid-cols-2">
                    <Input name="monthly_word_limit" type="number" min={0} defaultValue={p.monthly_word_limit} required />
                    <Input name="per_input_word_limit" type="number" min={0} defaultValue={p.per_input_word_limit} required />
                  </div>
                  <textarea name="features" defaultValue={p.features.join("\n")} className="min-h-20 rounded-md border bg-background px-3 py-2 text-sm" />
                  <div className="flex items-center justify-between">
                    <label className="flex items-center gap-2 text-sm">
                      <input name="is_active" type="checkbox" defaultChecked={p.is_active} />
                      Active
                    </label>
                    <Button type="submit" size="sm" loading={upsertPricing.isPending}>Save</Button>
                  </div>
                </form>
              ))
            )}
          </CardContent>
        </Card>

        <Card className="h-fit">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base"><ShieldCheck className="h-4 w-4 text-primary" /> System &amp; Gateway Status</CardTitle>
            <CardDescription>Live configuration state on the server.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 text-sm">
            <div className="flex items-center justify-between rounded-md border p-3">
              <span>Razorpay Payment Gateway</span>
              <Badge variant={billing.data?.payment_gateway?.enabled ? "success" : "warning"}>
                {billing.data?.payment_gateway?.enabled ? "Configured" : "Keys not set"}
              </Badge>
            </div>
            <div className="flex items-center justify-between rounded-md border p-3">
              <span>LLM Routing Policy</span>
              <Badge variant="outline">{humanize(providers.data?.policy ?? "unknown")}</Badge>
            </div>
            <div className="space-y-2">
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">AI Providers</p>
              {(providers.data?.providers ?? []).map((p) => (
                <div key={p.provider} className="flex items-center justify-between rounded-md border px-3 py-2 text-xs">
                  <span className="font-medium">{humanize(p.provider)}</span>
                  <Badge variant={!p.configured ? "secondary" : p.healthy ? "success" : "destructive"}>
                    {!p.configured ? "Not configured" : p.healthy ? "Healthy" : "Unreachable"}
                  </Badge>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      </div>
    </PageContainer>
  );
}
