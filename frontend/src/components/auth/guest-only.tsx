"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuthStore } from "@/stores/auth";

/** Redirects already-authenticated users away from login/register. */
export function GuestOnly({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const hydrated = useAuthStore((s) => s.hydrated);
  const authed = useAuthStore((s) => Boolean(s.accessToken || s.refreshToken));
  useEffect(() => {
    if (hydrated && authed && !window.location.search.includes("next=")) router.replace("/dashboard");
  }, [hydrated, authed, router]);
  return <>{children}</>;
}
