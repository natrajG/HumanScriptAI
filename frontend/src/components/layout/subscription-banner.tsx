"use client";
import Link from "next/link";
import { AlertTriangle } from "lucide-react";
import { useUsage } from "@/lib/api/output";
import { useMe } from "@/lib/api/auth";
import { Button } from "@/components/ui/button";

export function SubscriptionBanner() {
  const { data: me } = useMe();
  const { data: usage } = useUsage();
  if (!usage || me?.role === "admin") return null;
  if (usage.status !== "expired" && usage.status !== "canceled") return null;

  return (
    <div role="alert" className="flex flex-wrap items-center justify-between gap-2 border-b border-warning/40 bg-warning/10 px-4 py-2 text-sm">
      <div className="flex items-center gap-2">
        <AlertTriangle className="h-4 w-4 shrink-0 text-warning" aria-hidden />
        <span>Your free trial has ended. Choose a subscription plan to continue using AI writing, rewriting, and assessments.</span>
      </div>
      <Button asChild size="sm">
        <Link href="/settings#billing">Choose a plan</Link>
      </Button>
    </div>
  );
}
