import type { Metadata } from "next";
import { Suspense } from "react";
import { RewritePaperView } from "@/components/rewrite/rewrite-paper-view";

export const metadata: Metadata = { title: "Rewrite my paper" };

export default function Page() {
  return (
    <Suspense>
      <RewritePaperView />
    </Suspense>
  );
}
