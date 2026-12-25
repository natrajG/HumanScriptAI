import Link from "next/link";
import type { Metadata } from "next";
import { ArrowRight } from "lucide-react";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Logo } from "@/components/common/logo";

export const metadata: Metadata = { title: "Demo video" };

const CHAPTERS = [
  "0:00 — Start a thesis and define the research question",
  "0:33 — Choose evidence and review the proposed outline",
  "0:56 — Write a chapter and add a versioned flow diagram",
  "1:29 — Check coverage and compare a passage with a selected file",
  "2:05 — Prepare, freeze and download a revision",
  "2:28 — Rewrite an existing paper and compare the wording",
];

export default function DemoPage() {
  return (
    <PageContainer className="max-w-5xl">
      <Link href="/" aria-label="HumanScriptAI home" className="inline-flex"><Logo /></Link>
      <PageHeader
        title="From a research question to a thesis draft"
        description="Follow a study of walking routes in a fictional park, then compare a separate paper rewrite. This narrated, captioned tour uses sample data and simulated provider responses. No sign-in required."
      />
      <Card className="overflow-hidden">
        <CardContent className="p-0">
          <video src="/demo/rewrite-demo.mp4?v=2" poster="/demo/rewrite-demo-poster.png?v=2" controls playsInline
            className="w-full bg-black" data-testid="demo-video" />
        </CardContent>
      </Card>
      <ol className="list-decimal space-y-1 pl-5 text-sm text-muted-foreground">
        {CHAPTERS.map((c) => <li key={c}>{c}</li>)}
      </ol>
      <div className="flex flex-wrap gap-2">
        <Button asChild size="lg"><Link href="/projects/new">Start a paper or thesis <ArrowRight className="ml-1 h-4 w-4" /></Link></Button>
        <Button asChild size="lg" variant="outline"><Link href="/rewrite">Rewrite my paper</Link></Button>
        <Button asChild size="lg" variant="outline"><Link href="/walkthrough">Step-by-step guide</Link></Button>
        <Button asChild size="lg" variant="ghost"><Link href="/">Home</Link></Button>
      </div>
    </PageContainer>
  );
}
