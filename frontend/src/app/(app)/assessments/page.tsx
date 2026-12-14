import { Suspense } from "react";
import { AssessmentWorkspace } from "@/components/assessments/assessment-workspace";

export default function AssessmentsPage() {
  return <Suspense fallback={<p className="p-6">Loading assessments...</p>}><AssessmentWorkspace /></Suspense>;
}
