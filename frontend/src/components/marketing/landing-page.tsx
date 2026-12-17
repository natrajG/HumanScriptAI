"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { BookOpen, ClipboardCheck, Cpu, FileText, GraduationCap, PenLine, ShieldCheck, Sparkles, Stethoscope } from "lucide-react";
import { toast } from "sonner";
import { useMe } from "@/lib/api/auth";
import { usePricing, useRazorpayCreateOrder, useRazorpayVerify } from "@/lib/api/output";
import { errorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/stores/auth";
import type { PricingPlanOut } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Logo } from "@/components/common/logo";

type BillingCycle = "monthly" | "yearly";

declare global {
  interface Window {
    Razorpay?: new (opts: Record<string, unknown>) => {
      open: () => void;
      on: (event: string, handler: (resp: unknown) => void) => void;
    };
  }
}

function usd(value: number | null | undefined) {
  return `$${(value ?? 0).toFixed(0)}`;
}

async function ensureRazorpayScript() {
  if (window.Razorpay) return;
  await new Promise<void>((resolve, reject) => {
    const s = document.createElement("script");
    s.src = "https://checkout.razorpay.com/v1/checkout.js";
    s.async = true;
    s.onload = () => resolve();
    s.onerror = () => reject(new Error("Failed to load Razorpay SDK"));
    document.body.appendChild(s);
  });
}

export function LandingPage() {
  const [cycle, setCycle] = useState<BillingCycle>("monthly");
  const pricing = usePricing();
  const createOrder = useRazorpayCreateOrder();
  const verify = useRazorpayVerify();
  const hydrated = useAuthStore((s) => s.hydrated);
  const authed = useAuthStore((s) => Boolean(s.accessToken || s.refreshToken));
  const me = useMe(hydrated && authed);
  const plans = useMemo(() => (pricing.data ?? []).slice().sort((a, b) => a.sort_order - b.sort_order), [pricing.data]);

  const pay = async (plan: PricingPlanOut) => {
    if (!authed) {
      window.location.href = "/login?next=/";
      return;
    }
    if (plan.monthly_price_usd <= 0 && cycle === "monthly") {
      window.location.href = "/dashboard";
      return;
    }
    try {
      const order = await createOrder.mutateAsync({ plan_key: plan.plan_key, billing_cycle: cycle });
      await ensureRazorpayScript();
      if (!window.Razorpay) throw new Error("Razorpay SDK unavailable");
      if (order.currency !== "USD") {
        toast.info(`Charging ₹${(order.amount_minor / 100).toFixed(2)} (live rate: $1 = ₹${order.fx_rate_usd_to_inr.toFixed(2)})`);
      }
      const rz = new window.Razorpay({
        key: order.key_id,
        amount: order.amount_minor,
        currency: order.currency,
        name: "HumanScriptAI",
        description: `${plan.name} (${cycle})`,
        order_id: order.order_id,
        prefill: { email: me.data?.email, name: me.data?.full_name },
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
            toast.success(`Plan upgraded to ${plan.name}`);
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
    <main className="min-h-screen bg-background">
      <header className="border-b">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <Link href="/" aria-label="HumanScriptAI home"><Logo /></Link>
          <div className="flex shrink-0 items-center gap-2">
            <Button asChild variant="ghost"><Link href="/login">Sign in</Link></Button>
            <Button asChild><Link href="/register">Start free trial</Link></Button>
          </div>
        </div>
      </header>

      <section className="mx-auto grid max-w-6xl gap-8 px-4 py-10 lg:grid-cols-2 lg:items-center">
        <div className="space-y-4">
          <Badge variant="secondary">Research intelligently. Write naturally. Publish confidently.</Badge>
          <h1 className="font-serif text-4xl font-semibold leading-tight">Rewrite your research paper into natural, human-sounding academic text</h1>
          <p className="text-muted-foreground">
            Upload your paper (PDF, TXT or MD). HumanScriptAI splits it into its sections, rewrites every section while
            keeping your citations, numbers and references intact, shows the original and rewritten text side by side,
            and gives you the complete rewritten paper as DOCX, PDF or TXT.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button asChild size="lg"><Link href="/rewrite">Rewrite my paper</Link></Button>
            <Button asChild variant="outline" size="lg"><Link href="/demo">Watch demo video</Link></Button>
            <Button asChild variant="ghost" size="lg"><Link href="/walkthrough">How it works</Link></Button>
          </div>
        </div>
        <Card className="overflow-hidden">
          <CardHeader className="pb-3">
            <CardTitle>Demo: full product walkthrough</CardTitle>
            <CardDescription>A narrated screen recording covering the whole product—dashboard, new paper, literature, writing, quality, export, rewrite, and assess. No sign-in needed to watch.</CardDescription>
          </CardHeader>
          <CardContent>
            <video src="/demo/rewrite-demo.mp4" poster="/demo/rewrite-demo-poster.png" controls playsInline preload="metadata"
              className="w-full rounded-md border bg-black" />
          </CardContent>
        </Card>
      </section>

      <section className="mx-auto max-w-6xl space-y-6 px-4 pb-12">
        <div className="space-y-1">
          <h2 className="font-serif text-3xl font-semibold">What HumanScriptAI does</h2>
          <p className="text-sm text-muted-foreground">
            Four focused workflows for English academic manuscripts—you stay in control of every edit, citation, and submission decision.
          </p>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-base"><FileText className="h-4 w-4 text-primary" /> Rewrite My Paper</CardTitle>
            </CardHeader>
            <CardContent className="text-sm text-muted-foreground">
              Upload a PDF, TXT, or MD paper. Rewrites section by section with side-by-side comparison and DOCX, PDF, or TXT export.
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-base"><PenLine className="h-4 w-4 text-primary" /> New Research Paper</CardTitle>
            </CardHeader>
            <CardContent className="text-sm text-muted-foreground">
              Discover literature (PubMed, arXiv, OpenAlex, Crossref, Semantic Scholar), outline, draft with verified DOIs, and export to IEEE, ACM, Springer, Elsevier, or APA.
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-base"><Sparkles className="h-4 w-4 text-primary" /> Paragraph Humanizer</CardTitle>
            </CardHeader>
            <CardContent className="text-sm text-muted-foreground">
              Refine pasted passages or editor sections for clarity, flow, concision, and sentence variety while keeping citations and numbers intact.
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-base"><ClipboardCheck className="h-4 w-4 text-primary" /> Assess Document</CardTitle>
            </CardHeader>
            <CardContent className="text-sm text-muted-foreground">
              Run separate experimental writing-indicator and academic-quality checklist reports with downloadable PDF, DOCX, and JSON summaries.
            </CardContent>
          </Card>
        </div>
      </section>

      <section className="mx-auto max-w-6xl space-y-6 px-4 pb-12">
        <div className="space-y-1">
          <h2 className="font-serif text-3xl font-semibold">Who can use HumanScriptAI</h2>
          <p className="text-sm text-muted-foreground">
            Built for PhD scholars, researchers, faculty, and graduate students working on English academic papers across disciplines.
          </p>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-base"><Cpu className="h-4 w-4 text-primary" /> IT &amp; Engineering PhDs</CardTitle>
            </CardHeader>
            <CardContent className="text-sm text-muted-foreground">
              arXiv &amp; Crossref discovery, IEEE/ACM/Springer templates, BibTeX management, and terminology consistency checks.
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-base"><Stethoscope className="h-4 w-4 text-primary" /> Health &amp; Life Sciences</CardTitle>
            </CardHeader>
            <CardContent className="text-sm text-muted-foreground">
              PubMed &amp; OpenAlex search, structured citation verification, and local-first AI (never upload patient-identifiable data).
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-base"><BookOpen className="h-4 w-4 text-primary" /> Social Sciences &amp; Humanities</CardTitle>
            </CardHeader>
            <CardContent className="text-sm text-muted-foreground">
              APA &amp; Elsevier formatting, literature matrices, gap hypotheses, and author-voice preservation across long drafts.
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-base"><GraduationCap className="h-4 w-4 text-primary" /> Faculty &amp; Co-Authors</CardTitle>
            </CardHeader>
            <CardContent className="text-sm text-muted-foreground">
              Role-based editing and review, section version history, AI-use transparency logs, and independent pre-submission checks.
            </CardContent>
          </Card>
        </div>
        <p className="flex items-center gap-2 text-xs text-muted-foreground">
          <ShieldCheck className="h-4 w-4 shrink-0 text-primary" />
          Authors supply and verify all data, methods, figures, and scientific claims. HumanScriptAI never fabricates citations or guarantees third-party detector outcomes.
        </p>
      </section>

      <section className="mx-auto max-w-6xl px-4 pb-14">
        <div className="mb-5 flex items-center justify-between">
          <h2 className="font-serif text-3xl font-semibold">Pricing</h2>
          <div className="inline-flex rounded-lg border p-1 text-sm">
            <button type="button" className={`rounded-md px-3 py-1 ${cycle === "monthly" ? "bg-primary text-primary-foreground" : ""}`} onClick={() => setCycle("monthly")}>Monthly</button>
            <button type="button" className={`rounded-md px-3 py-1 ${cycle === "yearly" ? "bg-primary text-primary-foreground" : ""}`} onClick={() => setCycle("yearly")}>Yearly</button>
          </div>
        </div>
        {pricing.isLoading ? (
          <div className="grid gap-4 md:grid-cols-3">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-72" />)}</div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
            {plans.map((p) => {
              const isFree = (cycle === "monthly" ? p.monthly_price_usd : (p.yearly_price_usd ?? 0)) <= 0;
              const price = cycle === "monthly" ? p.monthly_price_usd : p.yearly_price_usd;
              return (
                <Card key={p.id} className={p.plan_key === "pro" ? "border-primary" : ""}>
                  <CardHeader>
                    <CardTitle className="flex items-center justify-between">{p.name}{p.plan_key === "pro" && <Badge>Popular</Badge>}</CardTitle>
                    <CardDescription>{p.description}</CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-3">
                    <div className="text-3xl font-bold">{usd(price)}<span className="text-sm font-normal text-muted-foreground">/{cycle === "monthly" ? "mo" : "yr"}</span></div>
                    <div className="text-sm text-muted-foreground">{p.monthly_word_limit.toLocaleString()} words/month · {p.per_input_word_limit.toLocaleString()} words/input</div>
                    <ul className="space-y-1 text-sm">{p.features.map((f) => <li key={f}>• {f}</li>)}</ul>
                    <Button className="w-full" variant={isFree ? "outline" : "default"} onClick={() => pay(p)} disabled={createOrder.isPending || verify.isPending}>
                      {isFree ? "Start Free" : "Upgrade"}
                    </Button>
                  </CardContent>
                </Card>
              );
            })}
          </div>
        )}
      </section>
    </main>
  );
}
