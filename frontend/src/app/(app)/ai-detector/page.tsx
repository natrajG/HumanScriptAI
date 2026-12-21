import type { Metadata } from "next";
import { Suspense } from "react";
import { WritingDetector } from "@/components/assessments/writing-detector";

export const metadata: Metadata = { title: "AI Writing Detector" };

export default function Page() {
  return <Suspense><WritingDetector /></Suspense>;
}
