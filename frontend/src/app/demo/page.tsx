import Link from "next/link";
import type { Metadata } from "next";
import { ArrowRight } from "lucide-react";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Logo } from "@/components/common/logo";

export const metadata: Metadata = { title: "Demo video" };

const CHAPTERS = [
  "Dashboard overview after sign-in",
  "Start a New Research Paper with the project wizard",
  "Project created: an 8-stage workflow from draft to export",
  "Literature Discovery finds and ranks real sources",
  "Outline & Plan generates a problem statement and research questions",
  "Writing Workspace drafts sections with cited AI proposals",
  "Quality Review checks the draft before submission",
  "Export Center produces IEEE / ACM / APA formatted output",
  "Rewrite My Paper: upload and rewrite an existing paper",
  "Live section-by-section rewrite progress",
  "Side-by-side comparison and download (DOCX / PDF / TXT)",
  "Assess Document: writing-indicator and academic-quality reports",
  "Settings and account management",
];

export default function DemoPage() {
  return (
    <PageContainer className="max-w-5xl">
      <Link href="/" aria-label="HumanScriptAI home" className="inline-flex"><Logo /></Link>
      <PageHeader
        title="Demo: full product walkthrough"
        description="A narrated, real screen recording of HumanScriptAI: from the dashboard, through a New Research Paper (literature discovery, outline, AI writing, quality review, export), to the Rewrite My Paper and Assess Document flows. No sign-in needed to watch."
      />
      <Card className="overflow-hidden">
        <CardContent className="p-0">
          <video src="/demo/rewrite-demo.mp4" poster="/demo/rewrite-demo-poster.png" controls playsInline
            className="w-full bg-black" data-testid="demo-video" />
        </CardContent>
      </Card>
      <ol className="list-decimal space-y-1 pl-5 text-sm text-muted-foreground">
        {CHAPTERS.map((c) => <li key={c}>{c}</li>)}
      </ol>
      <div className="flex flex-wrap gap-2">
        <Button asChild size="lg"><Link href="/rewrite">Try it with your paper <ArrowRight className="ml-1 h-4 w-4" /></Link></Button>
        <Button asChild size="lg" variant="outline"><Link href="/walkthrough">Step-by-step guide</Link></Button>
        <Button asChild size="lg" variant="ghost"><Link href="/">Home</Link></Button>
      </div>
    </PageContainer>
  );
}
