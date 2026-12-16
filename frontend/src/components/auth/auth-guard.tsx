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
  const isLoggingOut = useAuthStore((s) => s.isLoggingOut);
  const me = useMe(hydrated && authed);

  useEffect(() => {
    // Skip the login redirect during an intentional sign-out: that flow
    // navigates to the home page itself, and this effect would otherwise
    // win the race and send the user to /login?next=... instead.
    if (hydrated && !authed && !isLoggingOut) {
      router.replace(`/login?next=${encodeURIComponent(pathname || "/dashboard")}`);
    }
  }, [hydrated, authed, isLoggingOut, pathname, router]);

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
