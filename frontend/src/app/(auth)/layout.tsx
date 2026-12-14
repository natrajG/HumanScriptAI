import Link from "next/link";
import { Logo } from "@/components/common/logo";
import { ThemeToggle } from "@/components/common/theme-toggle";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <aside className="relative hidden flex-col justify-between overflow-hidden bg-gradient-to-br from-primary/10 via-background to-accent p-10 lg:flex">
        <Link href="/" aria-label="HumanScriptAI home" className="w-fit"><Logo size="lg" /></Link>
        <div className="max-w-md space-y-4">
          <h2 className="font-serif text-3xl font-semibold leading-tight">
            Write rigorous papers with an AI research team — and stay the author.
          </h2>
          <ul className="space-y-2 text-sm text-muted-foreground">
            <li>• Literature discovery from OpenAlex, Crossref, arXiv, Semantic Scholar and PubMed</li>
            <li>• Every reference verified against authoritative metadata — no invented citations</li>
            <li>• Every AI contribution is a proposal you accept or reject, logged for disclosure</li>
            <li>• Runs on local open models (Ollama) by default at zero token cost</li>
          </ul>
        </div>
        <p className="text-xs text-muted-foreground">© HumanScriptAI</p>
      </aside>
      <main id="main" className="flex flex-col">
        <div className="flex items-center justify-between p-4 lg:justify-end">
          <Link href="/" aria-label="HumanScriptAI home" className="lg:hidden"><Logo /></Link>
          <ThemeToggle />
        </div>
        <div className="flex flex-1 items-center justify-center p-6">
          <div className="w-full max-w-sm">{children}</div>
        </div>
      </main>
    </div>
  );
}
