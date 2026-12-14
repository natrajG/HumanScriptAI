import type { Metadata } from "next";
import { LiteratureView } from "@/components/literature/literature-view";

export const metadata: Metadata = { title: "Literature Library" };
export default function Page() {
  return <LiteratureView />;
}
