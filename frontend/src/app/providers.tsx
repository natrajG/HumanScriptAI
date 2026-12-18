"use client";
import { useState } from "react";
import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "next-themes";
import { toast } from "sonner";
import { ApiError, errorMessage } from "@/lib/api-client";
import { TooltipProvider } from "@/components/ui/tooltip";
import { Toaster } from "@/components/ui/sonner";

function shouldRetry(failureCount: number, error: unknown) {
  if (error instanceof ApiError && error.status >= 400 && error.status < 500) return false;
  return failureCount < 2;
}

/** Billing page a user is sent to once their trial/subscription no longer allows service use. */
export const BILLING_PATH = "/settings#billing";

/** True when the API rejected a request because the trial ended or the subscription lapsed. */
export function isSubscriptionRequired(error: unknown): error is ApiError {
  return error instanceof ApiError && error.status === 402;
}

/** Shared 402 handling for both query and mutation failures: toast once, then navigate to billing. */
export function handleSubscriptionRequired(error: unknown, navigate: (path: string) => void) {
  if (!isSubscriptionRequired(error)) return false;
  toast.error(errorMessage(error), { id: "subscription-required" });
  navigate(BILLING_PATH);
  return true;
}

function navigateToBilling(path: string) {
  if (typeof window === "undefined") return;
  if (window.location.pathname + window.location.hash === path) return;
  window.location.assign(path);
}

export function makeQueryClient() {
  return new QueryClient({
    queryCache: new QueryCache({
      onError: (error, query) => {
        if (query.meta?.silent) return;
        if (error instanceof ApiError && error.status === 401) return;
        if (handleSubscriptionRequired(error, navigateToBilling)) return;
        toast.error(errorMessage(error), { id: `q-${query.queryHash}` });
      },
    }),
    mutationCache: new MutationCache({
      onError: (error, _v, _c, mutation) => {
        if (mutation.meta?.silent) return;
        if (handleSubscriptionRequired(error, navigateToBilling)) return;
        toast.error(errorMessage(error));
      },
    }),
    defaultOptions: {
      queries: { staleTime: 15_000, retry: shouldRetry, refetchOnWindowFocus: false },
      mutations: { retry: false },
    },
  });
}

export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = useState(makeQueryClient);
  return (
    <ThemeProvider attribute="class" defaultTheme="system" enableSystem disableTransitionOnChange>
      <QueryClientProvider client={client}>
        <TooltipProvider delayDuration={250}>
          {children}
          <Toaster />
        </TooltipProvider>
      </QueryClientProvider>
    </ThemeProvider>
  );
}
