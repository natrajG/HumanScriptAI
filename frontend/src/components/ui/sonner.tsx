"use client";
import { useTheme } from "next-themes";
import { Toaster as Sonner } from "sonner";

export function Toaster() {
  const { resolvedTheme } = useTheme();
  return (
    <Sonner
      theme={(resolvedTheme as "light" | "dark" | undefined) ?? "system"}
      richColors
      closeButton
      position="bottom-right"
      toastOptions={{ classNames: { toast: "font-sans" } }}
    />
  );
}
