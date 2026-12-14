import { createApiClient } from "@/lib/api-client";
import { useAuthStore } from "@/stores/auth";

/** Application-wide API client bound to the auth store. */
export const api = createApiClient({
  tokens: {
    getAccessToken: () => useAuthStore.getState().accessToken,
    getRefreshToken: () => useAuthStore.getState().refreshToken,
    setTokens: (t) => useAuthStore.getState().setTokens(t),
    clear: () => useAuthStore.getState().clear(),
  },
});
