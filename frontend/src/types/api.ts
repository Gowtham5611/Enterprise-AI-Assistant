export type UserRole = "admin" | "manager" | "employee" | "viewer";
export type UserStatus = "pending" | "active" | "disabled";
export type RegistrationMode = "invite" | "approval" | "open";

export interface User {
  id: string;
  email: string;
  name: string;
  role: UserRole;
  department: string;
  status?: UserStatus;
  requested_department?: string | null;
  approved_by?: string | null;
  approved_at?: string | null;
  quota_max_documents?: number | null;
  quota_max_storage_mb?: number | null;
  quota_daily_chat_messages?: number | null;
  quota_daily_image_analyses?: number | null;
  quota_daily_research_jobs?: number | null;
  is_active: boolean;
  preferences: Record<string, unknown>;
}

export interface QuotaSummary {
  limits: {
    max_documents: number;
    max_storage_mb: number;
    daily_chat_messages: number;
    daily_image_analyses: number;
    daily_research_jobs: number;
  };
  usage: {
    documents_used: number;
    storage_bytes_used: number;
    storage_mb_used: number;
    chat_messages_today: number;
    image_analyses_today: number;
    research_jobs_today: number;
  };
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

export interface AuthResponse {
  tokens: TokenResponse;
  user: User;
  status?: "active";
  message?: string;
}

export interface RegisterPendingResponse {
  status: "pending";
  message: string;
}

export interface ApiErrorPayload {
  error?: {
    code: string;
    message: string;
    details?: unknown;
    request_id?: string | null;
  };
}
