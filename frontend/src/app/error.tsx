"use client";
import { useEffect } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";

// Root-level Next.js error boundary. Catches any uncaught client-side
// exception that bubbles up past route-level boundaries and shows a
// friendly message instead of the generic "Application error" crash screen.
export default function GlobalError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-4 p-6 text-center">
      <p className="text-sm font-medium text-primary">Error</p>
      <h1 className="font-serif text-3xl font-semibold">Something went wrong</h1>
      <p className="text-muted-foreground">An unexpected error occurred. You can try again or head back to your dashboard.</p>
      <div className="flex gap-2">
        <Button variant="outline" onClick={() => reset()}>Try again</Button>
        <Button asChild><Link href="/dashboard">Back to dashboard</Link></Button>
      </div>
    </main>
  );
}
