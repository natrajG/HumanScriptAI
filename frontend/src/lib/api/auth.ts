import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { qk } from "./keys";
import { useAuthStore } from "@/stores/auth";
import type { AuthProvidersOut, LoginIn, RegisterIn, TokenOut, UserOut, UserUpdate } from "@/lib/types";

export const authApi = {
  login: (body: LoginIn) => api.post<TokenOut>("/auth/login", body, { anonymous: true }),
  register: (body: RegisterIn) => api.post<TokenOut>("/auth/register", body, { anonymous: true }),
  logout: (refresh_token: string) => api.post<void>("/auth/logout", { refresh_token }, { anonymous: true }),
  me: () => api.get<UserOut>("/auth/me"),
  updateMe: (body: UserUpdate) => api.patch<UserOut>("/auth/me", body),
  providers: () => api.get<AuthProvidersOut>("/auth/providers", { anonymous: true }),
  googleStartUrl: (next = "/dashboard") => `${api.baseUrl}/auth/google/start?next=${encodeURIComponent(next)}`,
  forgotPassword: (email: string) => api.post<{ ok: boolean; message: string }>("/auth/forgot-password", { email }, { anonymous: true }),
  resetPassword: (token: string, new_password: string) =>
    api.post<{ ok: boolean; message: string }>("/auth/reset-password", { token, new_password }, { anonymous: true }),
};

export function useMe(enabled = true) {
  const setUser = useAuthStore((s) => s.setUser);
  return useQuery({
    queryKey: qk.me,
    enabled,
    queryFn: async () => {
      const u = await authApi.me();
      setUser(u);
      return u;
    },
    staleTime: 60_000,
  });
}

export function useLogin() {
  const setTokens = useAuthStore((s) => s.setTokens);
  const qc = useQueryClient();
  return useMutation({
    mutationFn: authApi.login,
    onSuccess: (t) => {
      qc.clear();
      setTokens(t);
    },
  });
}

export function useRegister() {
  const setTokens = useAuthStore((s) => s.setTokens);
  const qc = useQueryClient();
  return useMutation({
    mutationFn: authApi.register,
    onSuccess: (t) => {
      qc.clear();
      setTokens(t);
    },
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const rt = useAuthStore.getState().refreshToken;
      if (rt) await authApi.logout(rt).catch(() => undefined);
    },
    onSettled: () => {
      useAuthStore.getState().clear();
      qc.clear();
    },
  });
}

export function useUpdateMe() {
  const qc = useQueryClient();
  const setUser = useAuthStore((s) => s.setUser);
  return useMutation({
    mutationFn: authApi.updateMe,
    onSuccess: (u) => {
      setUser(u);
      qc.setQueryData(qk.me, u);
    },
  });
}

export function useAuthProviders() {
  return useQuery({ queryKey: qk.authProviders, queryFn: authApi.providers, staleTime: 60_000 });
}
