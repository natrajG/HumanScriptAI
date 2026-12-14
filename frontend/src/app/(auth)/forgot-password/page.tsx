"use client";
import { useState } from "react";
import Link from "next/link";
import { toast } from "sonner";
import { authApi } from "@/lib/api/auth";
import { errorMessage } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/common/field";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email.trim()) return;
    setBusy(true);
    try {
      const res = await authApi.forgotPassword(email.trim());
      setDone(res.message);
      toast.success("Check your email for a reset link");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="space-y-1.5">
        <h1 className="font-serif text-2xl font-semibold">Reset password</h1>
        <p className="text-sm text-muted-foreground">Enter your account email and we will send a password reset link.</p>
      </div>
      {done ? (
        <div className="space-y-4 rounded-md border bg-muted/30 p-4 text-sm">
          <p>{done}</p>
          <Button asChild variant="outline" className="w-full"><Link href="/login">Back to sign in</Link></Button>
        </div>
      ) : (
        <form onSubmit={submit} className="grid gap-4">
          <Field id="forgot-email" label="Email" required>
            <Input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          </Field>
          <Button type="submit" loading={busy} className="w-full">Send reset link</Button>
          <p className="text-center text-sm text-muted-foreground">
            Remembered it? <Link href="/login" className="font-medium text-primary hover:underline">Sign in</Link>
          </p>
        </form>
      )}
    </div>
  );
}
