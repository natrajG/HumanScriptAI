"use client";
import { useEffect } from "react";
import Link from "next/link";
import { FolderX } from "lucide-react";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/common/empty-state";

// Next.js error boundary for /projects/[id]/* routes. Catches any
// uncaught client-side exception (e.g. navigating directly to a
// non-existent project id) and shows a friendly message instead of
// the generic "Application error" crash screen.
export default function ProjectError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <div className="p-8">
      <EmptyState
        icon={FolderX}
        title="Project not found"
        description="This project may have been deleted, the link may be incorrect, or you don't have access to it."
        action={
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => reset()}>Try again</Button>
            <Button asChild><Link href="/projects">Back to projects</Link></Button>
          </div>
        }
      />
    </div>
  );
}
