import { Suspense } from "react";
import type { Metadata } from "next";
import { LoginForm } from "@/components/auth/login-form";
import { GuestOnly } from "@/components/auth/guest-only";

export const metadata: Metadata = { title: "Sign in" };

export default function LoginPage() {
  return (
    <GuestOnly>
      <h1 className="mb-1 font-serif text-2xl font-semibold">Welcome back</h1>
      <p className="mb-6 text-sm text-muted-foreground">Sign in to continue your research.</p>
      <Suspense>
        <LoginForm />
      </Suspense>
    </GuestOnly>
  );
}
