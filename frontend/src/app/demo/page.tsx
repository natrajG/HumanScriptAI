import Link from "next/link";
import type { Metadata } from "next";
import { ArrowRight } from "lucide-react";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Logo } from "@/components/common/logo";

export const metadata: Metadata = { title: "Demo video" };

const CHAPTERS = [
  "Sign in and open Rewrite My Paper",
  "Upload the paper PDF and choose Full rewrite",
  "Sections are detected and rewritten with live progress",
  "Original vs rewritten, side by side, per section",
  "Download the complete rewritten paper (DOCX / PDF / TXT)",
];

export default function DemoPage() {
  return (
    <PageContainer className="max-w-5xl">
      <Link href="/" aria-label="HumanScriptAI home" className="inline-flex"><Logo /></Link>
      <PageHeader
        title="Demo: rewrite a research paper"
        description="A real screen recording of HumanScriptAI rewriting an uploaded paper. No sign-in needed to watch."
      />
      <Card className="overflow-hidden">
        <CardContent className="p-0">
          <video src="/demo/rewrite-demo.mp4" poster="/demo/rewrite-demo-poster.png" controls autoPlay muted playsInline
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
