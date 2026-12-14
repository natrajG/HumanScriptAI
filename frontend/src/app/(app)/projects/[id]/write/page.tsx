import { Suspense } from "react";
import type { Metadata } from "next";
import { WriteWorkspace } from "@/components/write/write-workspace";

export const metadata: Metadata = { title: "Writing Workspace" };

export default function WritePage() {
  return (
    <Suspense>
      <WriteWorkspace />
    </Suspense>
  );
}
