export type UserRole = "admin" | "manager" | "employee" | "viewer";

export interface User {
  id: string;
  email: string;
  name: string;
  role: UserRole;
  department: string;
  is_active: boolean;
  preferences: Record<string, unknown>;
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
}

export interface ApiErrorPayload {
  error?: {
    code: string;
    message: string;
    details?: unknown;
    request_id?: string | null;
  };
}
