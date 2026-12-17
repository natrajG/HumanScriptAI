"use client";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useTheme } from "next-themes";
import { CheckCircle2, Cloud, Cpu, Monitor, Moon, Sun, XCircle } from "lucide-react";
import { toast } from "sonner";
import { useMe, useUpdateMe } from "@/lib/api/auth";
import {
  useAdminPricing, useBillingSummary, useGrantSubscription, useLLMProviders, usePricing,
  useRazorpayCreateOrder, useRazorpayVerify, useUpsertPricing, useUsage,
} from "@/lib/api/output";
import { errorMessage } from "@/lib/api-client";
import { profileSchema, type ProfileValues } from "@/lib/validation";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Field } from "@/components/common/field";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { ErrorState } from "@/components/common/empty-state";
import { UsageCard } from "@/components/dashboard/usage-card";
import { cn, formatNumber, formatUsd, humanize } from "@/lib/utils";

function ProfileCard() {
  const { data: me, isLoading } = useMe();
  const update = useUpdateMe();
  const form = useForm<ProfileValues>({
    resolver: zodResolver(profileSchema),
    values: me ? { full_name: me.full_name, affiliation: me.affiliation ?? "", orcid: me.orcid ?? "" } : undefined,
  });
  const errors = form.formState.errors;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Profile</CardTitle>
        <CardDescription>{me?.email}</CardDescription>
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <div className="space-y-3"><Skeleton className="h-10" /><Skeleton className="h-10" /><Skeleton className="h-10" /></div>
        ) : (
          <form
            className="space-y-4"
            onSubmit={form.handleSubmit((v) =>
              update.mutate(
                { full_name: v.full_name, affiliation: v.affiliation || null, orcid: v.orcid || null },
                { onSuccess: () => toast.success("Profile updated") },
              ),
            )}
          >
            <Field id="full_name" label="Full name" error={errors.full_name?.message} required>
              <Input autoComplete="name" {...form.register("full_name")} />
            </Field>
            <Field id="affiliation" label="Affiliation" error={errors.affiliation?.message}>
              <Input autoComplete="organization" {...form.register("affiliation")} />
            </Field>
            <Field id="orcid" label="ORCID iD" hint="Format 0000-0000-0000-0000" error={errors.orcid?.message}>
              <Input placeholder="0000-0000-0000-0000" {...form.register("orcid")} />
            </Field>
            <Button type="submit" loading={update.isPending} disabled={!form.formState.isDirty}>Save profile</Button>
          </form>
        )}
      </CardContent>
    </Card>
  );
}

function PrivacyCard() {
  const { data: me } = useMe();
  const update = useUpdateMe();
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Data & privacy</CardTitle>
        <CardDescription>Your manuscripts are never used to train models unless you opt in.</CardDescription>
      </CardHeader>
      <CardContent>
        <div className="flex items-start justify-between gap-4">
          <div>
            <Label htmlFor="training-consent" className="text-sm font-medium">Allow anonymised use for model improvement</Label>
            <p className="mt-1 text-xs text-muted-foreground">
              Off by default. When enabled, accepted/rejected AI suggestions may be used (anonymised) to improve writing
              quality. You can withdraw consent at any time.
            </p>
          </div>
          <Switch
            id="training-consent"
            checked={!!me?.training_consent}
            disabled={!me || update.isPending}
            onCheckedChange={(v) =>
              update.mutate({ training_consent: v }, { onSuccess: () => toast.success(v ? "Consent granted" : "Consent withdrawn") })
            }
          />
        </div>
      </CardContent>
    </Card>
  );
}

function ProvidersCard() {
  const { data, isLoading, error, refetch } = useLLMProviders();
  const providers = [...(data?.providers ?? [])].sort((a, b) => Number(b.local) - Number(a.local));
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">AI model providers</CardTitle>
        <CardDescription>
          Local Ollama models are used by default at no cost. Paid providers are only used for projects that explicitly allow them.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {isLoading ? (
          <Skeleton className="h-24" />
        ) : error ? (
          <ErrorState error={error} onRetry={() => refetch()} />
        ) : (
          <>
            <div className="flex flex-wrap gap-2 text-xs">
              <Badge variant="outline">Routing policy: {humanize(data?.policy ?? "unknown")}</Badge>
              <Badge variant={data?.paid_fallback ? "warning" : "success"}>Paid fallback {data?.paid_fallback ? "enabled" : "disabled"}</Badge>
            </div>
            <ul className="space-y-2">
              {providers.map((p) => (
                <li key={p.provider} className={cn("rounded-lg border p-3", p.local && "border-success/30 bg-success/5")}>
                  <div className="flex flex-wrap items-center gap-2">
                    {p.local ? <Cpu className="h-4 w-4 text-success" /> : <Cloud className="h-4 w-4 text-muted-foreground" />}
                    <span className="text-sm font-medium">{humanize(p.provider)}</span>
                    {p.local && <Badge variant="success">Local · $0</Badge>}
                    <span className="ml-auto flex items-center gap-1 text-xs">
                      {!p.configured ? (
                        <span className="text-muted-foreground">Not configured</span>
                      ) : p.healthy ? (
                        <><CheckCircle2 className="h-3.5 w-3.5 text-success" /> Healthy</>
                      ) : (
                        <><XCircle className="h-3.5 w-3.5 text-destructive" /> Unreachable</>
                      )}
                    </span>
                  </div>
                  {Object.keys(p.models).length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1">
                      {Object.entries(p.models).map(([tier, model]) => (
                        <Badge key={tier} variant="secondary" className="font-mono text-[11px]">{tier}: {model}</Badge>
                      ))}
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </>
        )}
      </CardContent>
    </Card>
  );
}

function UsageSection({ isAdmin }: { isAdmin: boolean }) {
  const { data, isLoading, error, refetch } = useUsage();
  if (isLoading) return <Skeleton className="h-48" />;
  if (error) return <ErrorState error={error} onRetry={() => refetch()} />;
  if (!data) return null;
  return (
    <div className="space-y-4">
      <UsageCard usage={data} />
      {isAdmin && data.by_model.length > 0 && (
        <Card>
          <CardHeader><CardTitle className="text-base">Usage by model</CardTitle></CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Provider</TableHead>
                  <TableHead>Model</TableHead>
                  <TableHead className="text-right">Calls</TableHead>
                  <TableHead className="text-right">Tokens</TableHead>
                  <TableHead className="text-right">Cost</TableHead>
                  <TableHead className="text-right">Avg latency</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.by_model.map((m) => (
                  <TableRow key={`${m.provider}/${m.model}`}>
                    <TableCell>{humanize(m.provider)}</TableCell>
                    <TableCell className="font-mono text-xs">{m.model}</TableCell>
                    <TableCell className="text-right tabular-nums">{m.calls}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatNumber(m.tokens)}</TableCell>
                    <TableCell className="text-right tabular-nums">{m.cost_usd === 0 ? "$0" : formatUsd(m.cost_usd)}</TableCell>
                    <TableCell className="text-right tabular-nums">{(m.avg_latency_ms / 1000).toFixed(1)} s</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function ThemeCard() {
  const { theme, setTheme } = useTheme();
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  const options = [
    { value: "light", label: "Light", icon: Sun },
    { value: "dark", label: "Dark", icon: Moon },
    { value: "system", label: "System", icon: Monitor },
  ];
  return (
    <Card>
      <CardHeader><CardTitle className="text-base">Appearance</CardTitle></CardHeader>
      <CardContent>
        <div role="radiogroup" aria-label="Theme" className="grid grid-cols-3 gap-2">
          {options.map(({ value, label, icon: Icon }) => (
            <button
              key={value}
              type="button"
              role="radio"
              aria-checked={mounted && theme === value}
              onClick={() => setTheme(value)}
              className={cn(
                "flex flex-col items-center gap-1 rounded-lg border p-3 text-sm hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                mounted && theme === value && "border-primary ring-1 ring-primary",
              )}
            >
              <Icon className="h-4 w-4" /> {label}
            </button>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

function PricingCard() {
  const { data: me } = useMe();
  const { data, isLoading, error, refetch } = usePricing();
  const billing = useBillingSummary();
  const createOrder = useRazorpayCreateOrder();
  const verify = useRazorpayVerify();
  const [cycle, setCycle] = useState<"monthly" | "yearly">("monthly");

  const sub = billing.data?.subscription;
  const gatewayEnabled = billing.data?.payment_gateway?.enabled ?? false;

  const upgrade = async (planKey: string, planName: string) => {
    try {
      const order = await createOrder.mutateAsync({ plan_key: planKey, billing_cycle: cycle });
      if (!window.Razorpay) {
        await new Promise<void>((resolve, reject) => {
          const s = document.createElement("script");
          s.src = "https://checkout.razorpay.com/v1/checkout.js";
          s.async = true;
          s.onload = () => resolve();
          s.onerror = () => reject(new Error("Failed to load Razorpay SDK"));
          document.body.appendChild(s);
        });
      }
      if (!window.Razorpay) throw new Error("Razorpay SDK unavailable");
      if (order.currency !== "USD") {
        toast.info(`Charging ₹${(order.amount_minor / 100).toFixed(2)} (live rate: $1 = ₹${order.fx_rate_usd_to_inr.toFixed(2)})`);
      }
      const rz = new window.Razorpay({
        key: order.key_id,
        amount: order.amount_minor,
        currency: order.currency,
        name: "HumanScriptAI",
        description: `${planName} (${cycle})`,
        order_id: order.order_id,
        prefill: { email: me?.email, name: me?.full_name },
        modal: {
          // Fires when the user closes the checkout without paying.
          ondismiss: () => toast.info("Payment cancelled. No charge was made."),
        },
        handler: async (resp: Record<string, string>) => {
          try {
            await verify.mutateAsync({
              razorpay_order_id: resp.razorpay_order_id,
              razorpay_payment_id: resp.razorpay_payment_id,
              razorpay_signature: resp.razorpay_signature,
            });
            toast.success(`Subscription activated: ${planName}`);
            // Send the user back to their workspace automatically once payment
            // is confirmed, instead of leaving them on the settings page.
            window.location.href = "/dashboard";
          } catch (err) {
            toast.error(`Payment received but activation failed: ${errorMessage(err)}. Contact support with your payment ID ${resp.razorpay_payment_id}.`);
          }
        },
      });
      rz.on("payment.failed", (resp: unknown) => {
        const description = (resp as { error?: { description?: string } })?.error?.description;
        toast.error(`Payment failed: ${description || "please try again."}`);
      });
      rz.open();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };

  return (
    <Card id="billing">
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
        <div>
          <CardTitle className="text-base">Subscription &amp; Pricing</CardTitle>
          <CardDescription>
            {sub ? `Current plan: ${humanize(sub.plan)} (${humanize(sub.status)})` : "Manage your subscription plan."}
          </CardDescription>
        </div>
        <div className="inline-flex rounded-lg border p-0.5 text-xs">
          <button type="button" className={cn("rounded-md px-2.5 py-1", cycle === "monthly" && "bg-primary text-primary-foreground")} onClick={() => setCycle("monthly")}>Monthly</button>
          <button type="button" className={cn("rounded-md px-2.5 py-1", cycle === "yearly" && "bg-primary text-primary-foreground")} onClick={() => setCycle("yearly")}>Yearly</button>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {sub?.status === "expired" && (
          <div role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive">
            Your free trial has ended. Choose a paid plan below to reactivate AI generation, rewriting, and exports.
          </div>
        )}
        {!gatewayEnabled && (
          <p className="text-xs text-muted-foreground">
            Online Razorpay checkout activates automatically once Razorpay keys are configured on the server.
          </p>
        )}
        {isLoading ? <Skeleton className="h-36" /> : error ? <ErrorState error={error} onRetry={() => refetch()} /> : (
          <div className="space-y-3">
            {(data ?? []).map((p) => {
              const price = cycle === "monthly" ? p.monthly_price_usd : (p.yearly_price_usd ?? 0);
              const isCurrent = sub?.plan === p.plan_key && sub?.status === "active";
              return (
                <div key={p.id} className={cn("rounded-lg border p-3", isCurrent && "border-primary bg-primary/5")}>
                  <div className="flex items-center justify-between gap-3">
                    <div className="font-medium">{p.name}</div>
                    <Badge variant={isCurrent ? "success" : p.is_active ? "outline" : "secondary"}>
                      {isCurrent ? "Current plan" : p.is_active ? "Available" : "Inactive"}
                    </Badge>
                  </div>
                  <p className="mt-1 text-sm text-muted-foreground">{p.description || "—"}</p>
                  <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-sm">
                    <div>
                      <span className="font-medium">${price}/{cycle === "monthly" ? "mo" : "yr"}</span>
                      <span className="text-muted-foreground"> · {formatNumber(p.monthly_word_limit)} words/mo</span>
                    </div>
                    {price > 0 && !isCurrent && (
                      <Button
                        size="sm"
                        disabled={!gatewayEnabled || createOrder.isPending || verify.isPending}
                        loading={createOrder.isPending}
                        onClick={() => upgrade(p.plan_key, p.name)}
                      >
                        Upgrade
                      </Button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function AdminSubscriptionsCard() {
  const grant = useGrantSubscription();
  const [email, setEmail] = useState("");
  const [planKey, setPlanKey] = useState("pro");
  const [status, setStatus] = useState("active");
  const [trialDays, setTrialDays] = useState("14");

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Admin: Grant subscription</CardTitle>
        <CardDescription>Activate or update a user&apos;s subscription plan by email.</CardDescription>
      </CardHeader>
      <CardContent>
        <form
          className="grid gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            grant.mutate(
              {
                email: email.trim(),
                plan_key: planKey,
                status,
                trial_days: status === "trialing" ? Number(trialDays || 14) : null,
              },
              {
                onSuccess: (res) => {
                  toast.success(`Updated ${res.email} → ${res.plan} (${res.status})`);
                  setEmail("");
                },
                onError: (err) => toast.error(errorMessage(err)),
              },
            );
          }}
        >
          <Field id="grant-email" label="User email" required>
            <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="researcher@university.edu" required />
          </Field>
          <div className="grid gap-2 sm:grid-cols-2">
            <label className="grid gap-1 text-xs font-medium">
              Plan
              <select className="h-9 rounded-md border bg-background px-2.5 text-sm" value={planKey} onChange={(e) => setPlanKey(e.target.value)}>
                <option value="free">Free</option>
                <option value="basic">Basic</option>
                <option value="pro">Pro</option>
                <option value="advanced">Advanced</option>
              </select>
            </label>
            <label className="grid gap-1 text-xs font-medium">
              Status
              <select className="h-9 rounded-md border bg-background px-2.5 text-sm" value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="active">Active</option>
                <option value="trialing">Trialing</option>
                <option value="expired">Expired</option>
              </select>
            </label>
          </div>
          {status === "trialing" && (
            <Field id="grant-trial-days" label="Trial days">
              <Input type="number" min={1} max={365} value={trialDays} onChange={(e) => setTrialDays(e.target.value)} />
            </Field>
          )}
          <div>
            <Button type="submit" size="sm" loading={grant.isPending}>Grant subscription</Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

function AdminPricingCard() {
  const { data, isLoading, error, refetch } = useAdminPricing();
  const save = useUpsertPricing();
  if (isLoading) return <Card><CardHeader><CardTitle className="text-base">Admin pricing</CardTitle></CardHeader><CardContent><Skeleton className="h-44" /></CardContent></Card>;
  if (error) return <Card><CardHeader><CardTitle className="text-base">Admin pricing</CardTitle></CardHeader><CardContent><ErrorState error={error} onRetry={() => refetch()} /></CardContent></Card>;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Admin pricing</CardTitle>
        <CardDescription>Update plan prices and limits in USD.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {(data ?? []).map((p) => (
          <form
            key={p.id}
            className="grid gap-2 rounded-lg border p-3"
            onSubmit={(e) => {
              e.preventDefault();
              const fd = new FormData(e.currentTarget);
              save.mutate({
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
              }, { onSuccess: () => toast.success(`${p.name} updated`) });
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
            <textarea name="features" defaultValue={p.features.join("\n")} className="min-h-24 rounded-md border bg-background px-3 py-2 text-sm" />
            <label className="flex items-center gap-2 text-sm">
              <input name="is_active" type="checkbox" defaultChecked={p.is_active} />
              Active
            </label>
            <div><Button type="submit" size="sm" loading={save.isPending}>Save</Button></div>
          </form>
        ))}
      </CardContent>
    </Card>
  );
}

export function SettingsView() {
  const { data: me } = useMe();
  const isAdmin = me?.role === "admin";
  return (
    <PageContainer className="max-w-5xl">
      <PageHeader title="Settings" description="Profile, privacy, appearance, and subscription." />
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="space-y-6">
          <ProfileCard />
          <PrivacyCard />
          <ThemeCard />
        </div>
        <div className="space-y-6">
          <PricingCard />
          {isAdmin && <ProvidersCard />}
          {isAdmin && <AdminSubscriptionsCard />}
          {isAdmin && <AdminPricingCard />}
        </div>
      </div>
      <UsageSection isAdmin={isAdmin} />
    </PageContainer>
  );
}
