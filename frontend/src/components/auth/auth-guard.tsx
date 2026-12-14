"use client";
import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import { useAuthStore } from "@/stores/auth";
import { useMe } from "@/lib/api/auth";

export function AuthGuard({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const hydrated = useAuthStore((s) => s.hydrated);
  const authed = useAuthStore((s) => Boolean(s.accessToken || s.refreshToken));
  const me = useMe(hydrated && authed);

  useEffect(() => {
    if (hydrated && !authed) router.replace(`/login?next=${encodeURIComponent(pathname || "/dashboard")}`);
  }, [hydrated, authed, pathname, router]);

  if (!hydrated || !authed || (me.isPending && !useAuthStore.getState().user)) {
    return (
      <div className="flex min-h-screen items-center justify-center" role="status" aria-live="polite">
        <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" aria-hidden />
        <span className="sr-only">Loading your workspace…</span>
      </div>
    );
  }
  return <>{children}</>;
}
