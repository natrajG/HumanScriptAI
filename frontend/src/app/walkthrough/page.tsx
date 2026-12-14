import Link from "next/link";
import type { Metadata } from "next";
import { ArrowRight, CheckCircle2, PlayCircle } from "lucide-react";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Logo } from "@/components/common/logo";

export const metadata: Metadata = { title: "How it works" };

const STEPS = [
  {
    title: "1. Open “Rewrite My Paper”",
    detail: "After signing in, click Rewrite My Paper in the sidebar (or on the dashboard).",
  },
  {
    title: "2. Upload your paper",
    detail: "Drop your PDF, TXT or MD file. Choose Full rewrite (recommended) or Light polish, then click Rewrite my paper.",
  },
  {
    title: "3. Watch every section being rewritten",
    detail: "The paper is split into Abstract, Introduction, … Conclusion. Each section is rewritten in the background with a live progress bar. Citations like [1], numbers and the References list are preserved.",
  },
  {
    title: "4. Review side by side",
    detail: "Each section shows Original on the left and Rewritten on the right. Click Edit on any section to adjust the wording yourself.",
  },
  {
    title: "5. Download the rewritten paper",
    detail: "Click DOCX, PDF or TXT to download the complete rewritten paper, including title, authors and references.",
  },
];

export default function WalkthroughPage() {
  return (
    <PageContainer className="max-w-4xl">
      <Link href="/" aria-label="HumanScriptAI home" className="inline-flex"><Logo /></Link>
      <PageHeader
        title="How HumanScriptAI works"
        description="Rewrite an existing research paper into natural, human-sounding academic text in five steps."
        actions={<Button asChild variant="outline"><Link href="/demo"><PlayCircle className="mr-1.5 h-4 w-4" /> Watch the demo video</Link></Button>}
      />
      <div className="grid gap-3">
        {STEPS.map((s) => (
          <Card key={s.title}>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-base">
                <CheckCircle2 className="h-4 w-4 text-primary" />
                {s.title}
              </CardTitle>
            </CardHeader>
            <CardContent className="pt-0">
              <p className="text-sm text-muted-foreground">{s.detail}</p>
            </CardContent>
          </Card>
        ))}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button asChild size="lg"><Link href="/rewrite">Rewrite my paper <ArrowRight className="ml-1 h-4 w-4" /></Link></Button>
        <Button asChild size="lg" variant="ghost"><Link href="/">Back to home</Link></Button>
      </div>
    </PageContainer>
  );
}
