"use client";
import { Suspense, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { toast } from "sonner";
import { authApi } from "@/lib/api/auth";
import { errorMessage } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/common/field";

function ResetForm() {
  const params = useSearchParams();
  const router = useRouter();
  const token = params.get("token") ?? "";
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (password.length < 10 || !/\d/.test(password) || !/[a-zA-Z]/.test(password)) {
      toast.error("Password must be at least 10 characters with letters and digits.");
      return;
    }
    if (password !== confirm) {
      toast.error("Passwords do not match.");
      return;
    }
    setBusy(true);
    try {
      const res = await authApi.resetPassword(token, password);
      toast.success(res.message);
      router.replace("/login");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  if (!token) {
    return (
      <div className="space-y-4 rounded-md border p-4 text-sm">
        <p className="text-destructive">Missing password reset token.</p>
        <Button asChild variant="outline" className="w-full"><Link href="/forgot-password">Request a new link</Link></Button>
      </div>
    );
  }

  return (
    <form onSubmit={submit} className="grid gap-4">
      <Field id="new-password" label="New password" hint="At least 10 characters with letters and digits." required>
        <Input type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
      </Field>
      <Field id="confirm-password" label="Confirm password" required>
        <Input type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required />
      </Field>
      <Button type="submit" loading={busy} className="w-full">Update password</Button>
    </form>
  );
}

export default function ResetPasswordPage() {
  return (
    <div className="space-y-6">
      <div className="space-y-1.5">
        <h1 className="font-serif text-2xl font-semibold">Choose a new password</h1>
        <p className="text-sm text-muted-foreground">Enter a strong new password for your account.</p>
      </div>
      <Suspense fallback={<p className="text-sm text-muted-foreground">Loading…</p>}>
        <ResetForm />
      </Suspense>
    </div>
  );
}
