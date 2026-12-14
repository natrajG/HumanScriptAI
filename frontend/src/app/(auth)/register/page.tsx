import type { Metadata } from "next";
import { RegisterForm } from "@/components/auth/register-form";
import { GuestOnly } from "@/components/auth/guest-only";

export const metadata: Metadata = { title: "Create account" };

export default function RegisterPage() {
  return (
    <GuestOnly>
      <h1 className="mb-1 font-serif text-2xl font-semibold">Create your account</h1>
      <p className="mb-6 text-sm text-muted-foreground">Start your first research paper in minutes.</p>
      <RegisterForm />
    </GuestOnly>
  );
}
