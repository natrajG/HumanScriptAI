import type { Metadata } from "next";
import { ProjectsList } from "@/components/projects/projects-list";

export const metadata: Metadata = { title: "My Research Projects" };
export default function Page() {
  return <ProjectsList />;
}
