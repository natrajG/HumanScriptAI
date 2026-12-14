"use client";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useWorkspaceStore, type RightPanelTab } from "@/stores/workspace";
import { AssistantTab } from "./assistant-tab";
import { RefinerTab } from "./refiner-tab";
import { QualityTab } from "./quality-tab";
import { CitationsTab } from "./citations-tab";
import { TechnicalTab } from "./technical-tab";

const TABS: { value: RightPanelTab; label: string }[] = [
  { value: "assistant", label: "Assistant" },
  { value: "refiner", label: "Humanizer" },
  { value: "quality", label: "Quality" },
  { value: "citations", label: "Citations" },
  { value: "technical", label: "Technical" },
];

export function RightPanel() {
  const tab = useWorkspaceStore((s) => s.rightTab);
  const setTab = useWorkspaceStore((s) => s.setRightTab);
  return (
    <aside aria-label="Writing assistant" className="flex h-full min-h-0 flex-col border-l bg-muted/10">
      <Tabs value={tab} onValueChange={(v) => setTab(v as RightPanelTab)} className="flex min-h-0 flex-1 flex-col">
        <TabsList className="m-2 grid h-auto grid-cols-5">
          {TABS.map((t) => (
            <TabsTrigger key={t.value} value={t.value} className="px-1 text-xs">{t.label}</TabsTrigger>
          ))}
        </TabsList>
        {/* Keep the assistant mounted so an in-flight stream survives tab switches */}
        {TABS.map((t) => (
          <TabsContent
            key={t.value}
            value={t.value}
            forceMount={t.value === "assistant" ? true : undefined}
            className="mt-0 min-h-0 flex-1 overflow-y-auto px-4 pb-6 data-[state=inactive]:hidden"
          >
            {t.value === "assistant" && <AssistantTab />}
            {t.value === "refiner" && <RefinerTab />}
            {t.value === "quality" && <QualityTab />}
            {t.value === "citations" && <CitationsTab />}
            {t.value === "technical" && <TechnicalTab />}
          </TabsContent>
        ))}
      </Tabs>
    </aside>
  );
}
