import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

export type RightPanelTab = "assistant" | "refiner" | "quality" | "citations" | "technical";

interface WorkspaceState {
  currentProjectId: string | null;
  activeSectionByProject: Record<string, string>;
  rightTab: RightPanelTab;
  sidebarCollapsed: boolean;
  mobileNavOpen: boolean;
  setCurrentProject: (id: string | null) => void;
  setActiveSection: (projectId: string, sectionId: string) => void;
  setRightTab: (tab: RightPanelTab) => void;
  toggleSidebar: () => void;
  setMobileNavOpen: (open: boolean) => void;
}

export const useWorkspaceStore = create<WorkspaceState>()(
  persist(
    (set) => ({
      currentProjectId: null,
      activeSectionByProject: {},
      rightTab: "assistant",
      sidebarCollapsed: false,
      mobileNavOpen: false,
      setCurrentProject: (currentProjectId) => set({ currentProjectId }),
      setActiveSection: (projectId, sectionId) =>
        set((s) => ({ activeSectionByProject: { ...s.activeSectionByProject, [projectId]: sectionId } })),
      setRightTab: (rightTab) => set({ rightTab }),
      toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
      setMobileNavOpen: (mobileNavOpen) => set({ mobileNavOpen }),
    }),
    {
      name: "hsai-workspace",
      storage: createJSONStorage(() => localStorage),
      partialize: (s) => ({
        currentProjectId: s.currentProjectId,
        activeSectionByProject: s.activeSectionByProject,
        rightTab: s.rightTab,
        sidebarCollapsed: s.sidebarCollapsed,
      }),
    },
  ),
);
