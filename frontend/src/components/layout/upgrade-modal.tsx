"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useMe } from "@/lib/api/auth";
import { useUsage } from "@/lib/api/output";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

const SESSION_KEY = "upgrade-modal-shown";

/** One-time popup prompting a user whose free trial has ended (or whose subscription was
 * canceled) to upgrade. Shown once per browser session so it doesn't nag on every navigation. */
export function UpgradeModal() {
  const router = useRouter();
  const { data: me } = useMe();
  const { data: usage } = useUsage();
  const [open, setOpen] = useState(false);

  const expired = !!usage && (usage.status === "expired" || usage.status === "canceled");
  const shouldPrompt = expired && me?.role !== "admin";

  useEffect(() => {
    if (!shouldPrompt) return;
    if (typeof window === "undefined") return;
    if (window.sessionStorage.getItem(SESSION_KEY) === "1") return;
    window.sessionStorage.setItem(SESSION_KEY, "1");
    setOpen(true);
  }, [shouldPrompt]);

  function goToBilling() {
    setOpen(false);
    router.push("/settings#billing");
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Your free trial has ended</DialogTitle>
          <DialogDescription>
            Upgrade to a paid plan to keep using AI writing, rewriting, and assessments without interruption.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>
            Maybe later
          </Button>
          <Button onClick={goToBilling}>Choose a plan</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
