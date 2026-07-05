import { STORAGE_KEYS } from "@/lib/config";

/** Decoded access-token claims we rely on (the rest are ignored). */
export interface AccessClaims {
  sub: string;
  email: string;
  is_super_admin: boolean;
  exp: number;
  iat: number;
}

export interface TokenPair {
  accessToken: string;
  refreshToken: string;
  /** Access-token TTL in seconds, from the login/refresh response. */
  expiresIn: number;
}

/** Base64url-decode and parse the JWT payload. Returns null when malformed. */
export function decodeAccessToken(token: string): AccessClaims | null {
  try {
    const payload = token.split(".")[1];
    if (!payload) return null;
    const json = atob(payload.replace(/-/g, "+").replace(/_/g, "/"));
    const decoded = decodeURIComponent(
      json
        .split("")
        .map((c) => `%${`00${c.charCodeAt(0).toString(16)}`.slice(-2)}`)
        .join(""),
    );
    return JSON.parse(decoded) as AccessClaims;
  } catch {
    return null;
  }
}

export const tokenStore = {
  getAccess(): string | null {
    return localStorage.getItem(STORAGE_KEYS.accessToken);
  },
  getRefresh(): string | null {
    return localStorage.getItem(STORAGE_KEYS.refreshToken);
  },
  /** Absolute expiry (epoch ms) of the access token, or 0 if unknown. */
  getExpiry(): number {
    const raw = localStorage.getItem(STORAGE_KEYS.accessExpiry);
    return raw ? Number(raw) : 0;
  },
  save(pair: TokenPair): void {
    localStorage.setItem(STORAGE_KEYS.accessToken, pair.accessToken);
    localStorage.setItem(STORAGE_KEYS.refreshToken, pair.refreshToken);
    localStorage.setItem(STORAGE_KEYS.accessExpiry, String(Date.now() + pair.expiresIn * 1000));
  },
  clear(): void {
    localStorage.removeItem(STORAGE_KEYS.accessToken);
    localStorage.removeItem(STORAGE_KEYS.refreshToken);
    localStorage.removeItem(STORAGE_KEYS.accessExpiry);
  },
  /** True when an access token exists and has not passed its recorded expiry. */
  hasValidAccess(skewMs = 0): boolean {
    const token = this.getAccess();
    if (!token) return false;
    const expiry = this.getExpiry();
    if (!expiry) return true;
    return Date.now() + skewMs < expiry;
  },
};
