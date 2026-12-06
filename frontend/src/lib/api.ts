import { useAuthStore } from "@/store/auth";
import type { ApiErrorPayload, AuthResponse, TokenResponse, User } from "@/types/api";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

export class ApiClientError extends Error {
  status: number;
  code: string;
  details?: unknown;

  constructor(status: number, message: string, code = "API_ERROR", details?: unknown) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

let refreshPromise: Promise<TokenResponse | null> | null = null;

export async function refreshAccessToken(): Promise<TokenResponse | null> {
  if (refreshPromise) return refreshPromise;
  const { refreshToken, setTokens, logout } = useAuthStore.getState();
  if (!refreshToken) return null;

  refreshPromise = (async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
      if (!res.ok) {
        logout();
        return null;
      }
      const tokens = (await res.json()) as TokenResponse;
      setTokens(tokens);
      return tokens;
    } catch {
      logout();
      return null;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit & { skipAuth?: boolean } = {}
): Promise<T> {
  const { skipAuth, headers: customHeaders, ...rest } = options;
  const state = useAuthStore.getState();

  const buildHeaders = (token: string | null) => {
    const h = new Headers(customHeaders);
    if (!h.has("Content-Type") && !(rest.body instanceof FormData)) {
      h.set("Content-Type", "application/json");
    }
    if (!skipAuth && token) {
      h.set("Authorization", `Bearer ${token}`);
    }
    return h;
  };

  let res = await fetch(`${API_BASE_URL}${path}`, {
    ...rest,
    headers: buildHeaders(state.accessToken),
  });

  if (res.status === 401 && !skipAuth && state.refreshToken) {
    const newTokens = await refreshAccessToken();
    if (newTokens) {
      res = await fetch(`${API_BASE_URL}${path}`, {
        ...rest,
        headers: buildHeaders(newTokens.access_token),
      });
    }
  }

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    let code = "API_ERROR";
    let details: unknown = undefined;
    try {
      const errJson = (await res.json()) as ApiErrorPayload;
      if (errJson.error) {
        message = errJson.error.message || message;
        code = errJson.error.code || code;
        details = errJson.error.details;
      }
    } catch {
      // ignore non-JSON error
    }
    throw new ApiClientError(res.status, message, code, details);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const authApi = {
  login: (email: string, password: string) =>
    apiFetch<AuthResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
      skipAuth: true,
    }),
  register: (payload: {
    email: string;
    name: string;
    password: string;
    department: string;
  }) =>
    apiFetch<AuthResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
      skipAuth: true,
    }),
  me: () => apiFetch<User>("/auth/me"),
  logout: (refreshToken: string | null) =>
    apiFetch<{ message: string }>("/auth/logout", {
      method: "POST",
      body: JSON.stringify({ refresh_token: refreshToken }),
    }),
  updateMe: (payload: {
    name?: string;
    department?: string;
    preferences?: Record<string, unknown>;
  }) =>
    apiFetch<User>("/users/me", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
};
