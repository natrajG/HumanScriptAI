"use client";
import { createContext, useContext } from "react";
import type { SectionEditorController } from "./use-section-editor";

export const SectionEditorContext = createContext<SectionEditorController | null>(null);

export function useSectionEditorContext(): SectionEditorController {
  const ctx = useContext(SectionEditorContext);
  if (!ctx) throw new Error("useSectionEditorContext must be used inside SectionEditorContext.Provider");
  return ctx;
}
