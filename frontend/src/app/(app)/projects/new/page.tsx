import type { Metadata } from "next";
import { NewProjectWizard } from "@/components/projects/new-project-wizard";

export const metadata: Metadata = { title: "New Research Paper" };
export default function Page() {
  return <NewProjectWizard />;
}
