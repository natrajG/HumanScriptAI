import { Cpu, Cloud } from "lucide-react";
import type { UsageOut } from "@/lib/types";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Badge } from "@/components/ui/badge";
import { formatDate, formatNumber, formatUsd } from "@/lib/utils";

export function UsageCard({ usage }: { usage: UsageOut }) {
  const quota = usage.monthly_paid_token_quota;
  const pct = quota > 0 ? Math.min(100, (usage.paid_tokens_used / quota) * 100) : 0;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">AI usage this period</CardTitle>
        <CardDescription>Since {formatDate(usage.period_start)}{usage.plan ? ` · ${usage.plan} plan` : ""}</CardDescription>
        {usage.status === "trialing" && usage.trial_ends_at && (
          <div className="pt-1 text-xs text-primary">Free trial active until {formatDate(usage.trial_ends_at)}</div>
        )}
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="rounded-lg border border-success/30 bg-success/5 p-3">
            <p className="flex items-center gap-1.5 text-xs font-medium text-success"><Cpu className="h-3.5 w-3.5" /> Local models (Ollama)</p>
            <p className="mt-1 text-xl font-semibold tabular-nums">{formatNumber(usage.local_tokens_used)}</p>
            <p className="text-xs text-muted-foreground">tokens · <strong className="text-success">$0.00</strong> — runs on your own hardware</p>
          </div>
          <div className="rounded-lg border p-3">
            <p className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground"><Cloud className="h-3.5 w-3.5" /> Paid providers</p>
            <p className="mt-1 text-xl font-semibold tabular-nums">{formatNumber(usage.paid_tokens_used)}</p>
            <p className="text-xs text-muted-foreground">tokens · {formatUsd(usage.cost_usd_period)}</p>
          </div>
        </div>
        {quota > 0 && (
          <div className="space-y-1">
            <div className="flex justify-between text-xs text-muted-foreground">
              <span>Paid token quota</span>
              <span>{formatNumber(usage.paid_tokens_used)} / {formatNumber(quota)}</span>
            </div>
            <Progress value={pct} aria-label="Paid token quota used" />
          </div>
        )}
        {usage.by_model.length > 0 && (
          <ul className="divide-y text-sm">
            {usage.by_model.map((m) => (
              <li key={`${m.provider}-${m.model}`} className="flex items-center justify-between gap-2 py-1.5">
                <span className="flex min-w-0 items-center gap-2">
                  <Badge variant={m.provider === "ollama" ? "success" : "outline"}>{m.provider}</Badge>
                  <span className="truncate">{m.model}</span>
                </span>
                <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
                  {formatNumber(m.calls)} calls · {formatNumber(m.tokens)} tok · {m.provider === "ollama" ? "$0" : formatUsd(m.cost_usd)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
