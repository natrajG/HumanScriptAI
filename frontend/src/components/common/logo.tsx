import Image from "next/image";
import { cn } from "@/lib/utils";

type LogoSize = "sm" | "md" | "lg";

const SIZE_CLASS: Record<LogoSize, string> = {
  sm: "gap-2 text-base [&_img]:h-7 [&_img]:w-7",
  md: "gap-2 text-lg [&_img]:h-9 [&_img]:w-9",
  lg: "gap-3 text-2xl [&_img]:h-12 [&_img]:w-12",
};

export function Logo(
  { className, compact = false, size = "md" }: { className?: string; compact?: boolean; size?: LogoSize },
) {
  return (
    <span
      role="img"
      aria-label="HumanScriptAI"
      className={cn("inline-flex shrink-0 items-center whitespace-nowrap font-semibold leading-none tracking-tight text-foreground", SIZE_CLASS[size], className)}
    >
      <Image src="/brand/humanscriptai-mark.svg" alt="" aria-hidden="true" width={48} height={48} className="shrink-0" />
      {!compact && (
        <span aria-hidden="true">HumanScript<span className="text-primary">AI</span></span>
      )}
    </span>
  );
}
