import { useAuthStore } from "@/store/auth";
import type {
  ApiErrorPayload,
  AuthResponse,
  QuotaSummary,
  RegisterPendingResponse,
  TokenResponse,
  User,
  UserRole,
  UserStatus,
} from "@/types/api";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ||
  (typeof window !== "undefined" && window.location.hostname.endsWith(".cloudfront.net")
    ? "/api/v1"
    : "http://localhost:8000/api/v1");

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
  config: () =>
    apiFetch<{ registration_enabled: boolean; registration_mode?: "invite" | "approval" | "open" }>(
      "/auth/config",
      {
        skipAuth: true,
      }
    ),
  login: (email: string, password: string, portal: "user" | "admin" = "user") =>
    apiFetch<AuthResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password, portal }),
      skipAuth: true,
    }),
  register: (payload: {
    email: string;
    name: string;
    password: string;
    department: string;
    terms_accepted?: boolean;
    website?: string;
  }) =>
    apiFetch<AuthResponse | RegisterPendingResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
      skipAuth: true,
    }),
  me: () => apiFetch<User>("/auth/me"),
  quotas: () => apiFetch<QuotaSummary>("/users/me/quotas"),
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

export const adminUsersApi = {
  list: (statusFilter?: UserStatus) =>
    apiFetch<User[]>(statusFilter ? `/admin/users?status=${statusFilter}` : "/admin/users"),
  approve: (
    userId: string,
    payload: {
      role: UserRole;
      department?: string;
      quota_max_documents?: number;
      quota_max_storage_mb?: number;
      quota_daily_chat_messages?: number;
      quota_daily_image_analyses?: number;
      quota_daily_research_jobs?: number;
    }
  ) =>
    apiFetch<User>(`/admin/users/${userId}/approve`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  bulkApprove: (userIds: string[], role: UserRole = "employee") =>
    apiFetch<User[]>("/admin/users/bulk-approve", {
      method: "POST",
      body: JSON.stringify({ user_ids: userIds, role }),
    }),
  reject: (userId: string) =>
    apiFetch<User>(`/admin/users/${userId}/reject`, {
      method: "POST",
    }),
};

export interface PresignedUploadResponse {
  document_id: string;
  upload_url: string;
  storage_key: string;
  expires_in: number;
  max_bytes: number;
  storage_backend: string;
}

export interface JobStatus {
  job_id: string;
  owner_id: string;
  job_type: string;
  status: string;
  stage: string;
  progress_percent: number;
  document_id?: string | null;
  result_key?: string | null;
  download_url?: string | null;
  result?: Record<string, unknown> | null;
  error?: string | null;
  updated_at?: string | null;
}

export const jobsApi = {
  get: (jobId: string) => apiFetch<JobStatus>(`/jobs/${jobId}`),
};

export async function uploadDocumentWithPresignedFallback(
  file: File,
  opts: { visibility: string; folder: string; tags: string }
): Promise<void> {
  const tagList = opts.tags
    .split(",")
    .map((t) => t.trim())
    .filter(Boolean);
  try {
    const presign = await apiFetch<PresignedUploadResponse>("/documents/upload-url", {
      method: "POST",
      body: JSON.stringify({
        filename: file.name,
        content_type: file.type || "application/octet-stream",
        size_bytes: file.size,
        visibility: opts.visibility,
        folder: opts.folder || "/",
        tags: tagList,
      }),
    });
    const putRes = await fetch(presign.upload_url, {
      method: "PUT",
      headers: { "Content-Type": file.type || "application/octet-stream" },
      body: file,
    });
    if (!putRes.ok) {
      throw new ApiClientError(putRes.status, "Direct S3 upload failed");
    }
    await apiFetch("/documents/confirm", {
      method: "POST",
      body: JSON.stringify({ document_id: presign.document_id }),
    });
    return;
  } catch (err) {
    if (err instanceof ApiClientError && err.code !== "PRESIGNED_UPLOAD_UNSUPPORTED") {
      throw err;
    }
  }
  const fd = new FormData();
  fd.append("files", file);
  fd.append("visibility", opts.visibility);
  fd.append("folder", opts.folder || "/");
  fd.append("tags", opts.tags);
  await apiFetch("/documents/upload", {
    method: "POST",
    body: fd,
  });
}

export interface ChatAttachmentUploadResult {
  attachment_id: string;
  storage_key: string;
  filename: string;
  mime_type: string;
  size_bytes: number;
}

export async function uploadChatAttachmentWithPresignedFallback(
  file: File
): Promise<ChatAttachmentUploadResult> {
  const presign = await apiFetch<{
    attachment_id: string;
    storage_key: string;
    filename: string;
    upload_url: string;
    direct_s3: boolean;
    max_bytes: number;
  }>("/chat/attachments/upload-url", {
    method: "POST",
    body: JSON.stringify({
      filename: file.name,
      content_type: file.type || "image/png",
      size_bytes: file.size,
    }),
  });

  if (presign.direct_s3 && presign.upload_url.startsWith("http")) {
    const putRes = await fetch(presign.upload_url, {
      method: "PUT",
      headers: { "Content-Type": file.type || "image/png" },
      body: file,
    });
    if (!putRes.ok) {
      throw new ApiClientError(putRes.status, "Direct S3 image upload failed");
    }
    return {
      attachment_id: presign.attachment_id,
      storage_key: presign.storage_key,
      filename: presign.filename,
      mime_type: file.type || "image/png",
      size_bytes: file.size,
    };
  }

  const fd = new FormData();
  fd.append("file", file);
  return apiFetch<ChatAttachmentUploadResult>("/chat/attachments/upload", {
    method: "POST",
    body: fd,
  });
}
