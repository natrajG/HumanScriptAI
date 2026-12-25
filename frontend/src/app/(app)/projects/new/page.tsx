import type { Metadata } from "next";
import { NewProjectWizard } from "@/components/projects/new-project-wizard";

export const metadata: Metadata = { title: "New paper or thesis" };
export default function Page() {
  return <NewProjectWizard />;
}
