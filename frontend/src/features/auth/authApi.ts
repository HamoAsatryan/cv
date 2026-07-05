import { api } from "@/lib/api/client";
import { tokenStore } from "@/lib/api/tokenStore";
import type { TokenResponse, UserResponse } from "@/types/api";

export interface LoginInput {
  email: string;
  password: string;
}

export interface RegisterInput {
  email: string;
  password: string;
  full_name: string;
}

/** Authenticate and persist the token pair. Returns the fresh access claims subject. */
export async function login(input: LoginInput): Promise<TokenResponse> {
  const res = await api.post<TokenResponse>("identity", "/auth/login", input, { auth: false });
  tokenStore.save({
    accessToken: res.access_token,
    refreshToken: res.refresh_token,
    expiresIn: res.expires_in,
  });
  return res;
}

export async function register(input: RegisterInput): Promise<UserResponse> {
  return api.post<UserResponse>("identity", "/auth/register", input, { auth: false });
}

/** Revoke the refresh token server-side, then clear local tokens. */
export async function logout(): Promise<void> {
  const refresh = tokenStore.getRefresh();
  try {
    if (refresh) {
      await api.post<void>("identity", "/auth/logout", { refresh_token: refresh }, { auth: false });
    }
  } finally {
    tokenStore.clear();
  }
}

export function getCurrentUser(): Promise<UserResponse> {
  return api.get<UserResponse>("identity", "/users/me");
}

export function updateProfile(fullName: string): Promise<UserResponse> {
  return api.patch<UserResponse>("identity", "/users/me", { full_name: fullName });
}

export function changePassword(currentPassword: string, newPassword: string): Promise<void> {
  return api.post<void>("identity", "/users/me/password", {
    current_password: currentPassword,
    new_password: newPassword,
  });
}
