import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";
import type { TokenOut, UserOut } from "@/lib/types";

interface AuthState {
  /** Access token lives in memory only (not persisted). */
  accessToken: string | null;
  /** Rotating refresh token; persisted so sessions survive reloads. */
  refreshToken: string | null;
  expiresAt: number | null;
  user: UserOut | null;
  hydrated: boolean;
  setTokens: (t: TokenOut) => void;
  setUser: (u: UserOut | null) => void;
  clear: () => void;
  setHydrated: () => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      accessToken: null,
      refreshToken: null,
      expiresAt: null,
      user: null,
      hydrated: false,
      setTokens: (t) =>
        set({ accessToken: t.access_token, refreshToken: t.refresh_token, expiresAt: Date.now() + t.expires_in * 1000 }),
      setUser: (user) => set({ user }),
      clear: () => set({ accessToken: null, refreshToken: null, expiresAt: null, user: null }),
      setHydrated: () => set({ hydrated: true }),
    }),
    {
      name: "hsai-auth",
      storage: createJSONStorage(() => localStorage),
      partialize: (s) => ({ refreshToken: s.refreshToken, user: s.user }),
      onRehydrateStorage: () => (state) => state?.setHydrated(),
    },
  ),
);

export const isAuthenticated = () => {
  const s = useAuthStore.getState();
  return Boolean(s.accessToken || s.refreshToken);
};
