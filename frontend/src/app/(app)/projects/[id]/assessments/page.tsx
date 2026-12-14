"use client";

import { Suspense } from "react";
import { AssessmentWorkspace } from "@/components/assessments/assessment-workspace";
import { useProjectId } from "@/hooks/use-project-id";

export default function ProjectAssessmentsPage() {
  const id = useProjectId();
  return <Suspense fallback={<p className="p-6">Loading assessments...</p>}><AssessmentWorkspace projectId={id} /></Suspense>;
}
