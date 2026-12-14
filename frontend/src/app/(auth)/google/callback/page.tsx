"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuthStore } from "@/stores/auth";

function parseHash(hash: string) {
  const raw = hash.startsWith("#") ? hash.slice(1) : hash;
  const p = new URLSearchParams(raw);
  const access = p.get("access_token");
  const refresh = p.get("refresh_token");
  const expires = Number(p.get("expires_in") || "0");
  const next = p.get("next");
  return { access, refresh, expires, next };
}

function safeNext(next: string | null): string {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/dashboard";
}

export default function GoogleCallbackPage() {
  const router = useRouter();
  const setTokens = useAuthStore((s) => s.setTokens);

  useEffect(() => {
    const { access, refresh, expires } = parseHash(window.location.hash);
    const target = safeNext(new URLSearchParams(window.location.hash.slice(1)).get("next"));
    if (!access || !refresh || !Number.isFinite(expires) || expires <= 0) {
      router.replace("/login?error=google-auth-failed");
      return;
    }
    setTokens({ access_token: access, refresh_token: refresh, token_type: "bearer", expires_in: expires });
    history.replaceState(null, "", "/login");
    router.replace(target);
  }, [router, setTokens]);

  return <p className="text-sm text-muted-foreground">Finishing Google sign in…</p>;
}
