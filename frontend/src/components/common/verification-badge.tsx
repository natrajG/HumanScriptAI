import { AlertTriangle, BadgeCheck, CircleHelp, SearchX, ShieldAlert, XCircle } from "lucide-react";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { SimpleTooltip } from "@/components/ui/tooltip";
import { humanize } from "@/lib/utils";

const MAP: Record<string, { variant: BadgeProps["variant"]; icon: typeof BadgeCheck; hint: string }> = {
  verified: { variant: "success", icon: BadgeCheck, hint: "Metadata matches an authoritative registry." },
  mismatch: { variant: "warning", icon: AlertTriangle, hint: "Registry metadata differs from this entry." },
  suspicious: { variant: "destructive", icon: ShieldAlert, hint: "Entry looks unreliable — check carefully." },
  not_found: { variant: "destructive", icon: SearchX, hint: "No matching record was found." },
  error: { variant: "muted", icon: XCircle, hint: "Verification could not complete." },
  unverified: { variant: "muted", icon: CircleHelp, hint: "Not verified yet." },
};

export function VerificationBadge({ status, problems }: { status: string; problems?: string[] }) {
  const cfg = MAP[status] ?? MAP.unverified;
  const Icon = cfg.icon;
  const badge = (
    <Badge variant={cfg.variant} className="gap-1" tabIndex={0}>
      <Icon className="h-3 w-3" aria-hidden />
      {humanize(status)}
    </Badge>
  );
  return (
    <SimpleTooltip
      content={
        <div className="max-w-xs space-y-1">
          <p>{cfg.hint}</p>
          {problems && problems.length > 0 && (
            <ul className="list-disc pl-4">{problems.map((p, i) => <li key={i}>{p}</li>)}</ul>
          )}
        </div>
      }
    >
      {badge}
    </SimpleTooltip>
  );
}
