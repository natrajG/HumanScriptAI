import type { Metadata } from "next";
import { ReferencesView } from "@/components/references/references-view";

export const metadata: Metadata = { title: "Reference Manager" };
export default function Page() {
  return <ReferencesView />;
}
