import { describe, expect, it, vi } from "vitest";
import { ApiError, createApiClient, type TokenStore } from "./api-client";
import type { TokenOut } from "./types";

function memoryTokens(access: string | null, refresh: string | null): TokenStore & { access: string | null; refresh: string | null } {
  return {
    access,
    refresh,
    getAccessToken() { return this.access; },
    getRefreshToken() { return this.refresh; },
    setTokens(t: TokenOut) { this.access = t.access_token; this.refresh = t.refresh_token; },
    clear() { this.access = null; this.refresh = null; },
  };
}

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

describe("api client", () => {
  it("shares a single in-flight refresh across concurrent 401s", async () => {
    const tokens = memoryTokens("old-access", "refresh-1");
    let refreshCalls = 0;
    const fetchImpl = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const auth = new Headers(init?.headers).get("Authorization");
      if (url.endsWith("/auth/refresh")) {
        refreshCalls++;
        expect(JSON.parse(String(init?.body))).toEqual({ refresh_token: "refresh-1" });
        await new Promise((r) => setTimeout(r, 20));
        return json(200, { access_token: "new-access", refresh_token: "refresh-2", token_type: "bearer", expires_in: 900 });
      }
      if (auth === "Bearer new-access") return json(200, { url });
      return json(401, { detail: "Token expired" });
    });
    const client = createApiClient({ baseUrl: "http://api/api/v1", fetchImpl: fetchImpl as typeof fetch, tokens });

    const results = await Promise.all([
      client.get<{ url: string }>("/projects"),
      client.get<{ url: string }>("/dashboard"),
      client.get<{ url: string }>("/usage"),
    ]);

    expect(refreshCalls).toBe(1);
    expect(results.map((r) => r.url)).toEqual([
      "http://api/api/v1/projects",
      "http://api/api/v1/dashboard",
      "http://api/api/v1/usage",
    ]);
    expect(tokens.access).toBe("new-access");
    expect(tokens.refresh).toBe("refresh-2");
  });

  it("clears the session when refresh is rejected", async () => {
    const tokens = memoryTokens("a", "r");
    const onAuthFailure = vi.fn();
    const fetchImpl = vi.fn(async (input: RequestInfo | URL) =>
      String(input).endsWith("/auth/refresh") ? json(401, { detail: "revoked" }) : json(401, { detail: "Not authenticated" }),
    );
    const client = createApiClient({ baseUrl: "/api/v1", fetchImpl: fetchImpl as typeof fetch, tokens, onAuthFailure });
    await expect(client.get("/auth/me")).rejects.toMatchObject({ status: 401, detail: "Not authenticated" });
    expect(onAuthFailure).toHaveBeenCalledTimes(1);
    expect(tokens.refresh).toBeNull();
  });

  it("maps error bodies to ApiError with detail", async () => {
    const tokens = memoryTokens("a", null);
    const fetchImpl = vi.fn(async () => json(409, { detail: { message: "Version conflict", version: 4 } }));
    const client = createApiClient({ baseUrl: "/api/v1", fetchImpl: fetchImpl as typeof fetch, tokens });
    const err = await client.patch("/sections/x", { content_html: "<p/>" }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(409);
    expect((err as ApiError).detail).toBe("Version conflict");
    expect((err as ApiError).rawDetail).toEqual({ message: "Version conflict", version: 4 });
  });

  it("builds query strings skipping null/undefined", () => {
    const client = createApiClient({ baseUrl: "/api/v1", tokens: memoryTokens(null, null) });
    expect(client.buildUrl("/references", { q: "a b", page: 2, x: undefined, y: null })).toBe("/api/v1/references?q=a+b&page=2");
  });
});
