/**
 * Per-service base URLs.
 *
 * The backend is a set of independent ASGI apps. Each logical surface may be
 * served on its own port, or behind a single gateway. These are read from Vite
 * env vars at build time, with localhost dev defaults.
 */
function url(value: string | undefined, fallback: string): string {
  const raw = (value ?? fallback).trim();
  return raw.endsWith("/") ? raw.slice(0, -1) : raw;
}

export const API = {
  /** Identity: /auth, /users, /organizations, /projects */
  identity: url(import.meta.env.VITE_IDENTITY_URL, "http://localhost:8001"),
  /** Read-only platform: /health, /dashboard, /analytics, /business, /recommendations, /system */
  platform: url(import.meta.env.VITE_PLATFORM_URL, "http://localhost:8000"),
  /** Cameras: /cameras */
  cameras: url(import.meta.env.VITE_CAMERAS_URL, "http://localhost:8002"),
  /** Zones: /zones */
  zones: url(import.meta.env.VITE_ZONES_URL, "http://localhost:8003"),
  /** Processing: /processing */
  processing: url(import.meta.env.VITE_PROCESSING_URL, "http://localhost:8003"),
  /** Runtime: /runtime */
  runtime: url(import.meta.env.VITE_RUNTIME_URL, "http://localhost:8004"),
  /** Video Analysis: /videos */
  videos: url(import.meta.env.VITE_VIDEO_URL, "http://localhost:8005"),
} as const;

export type ApiService = keyof typeof API;

/** Local-storage keys owned by the frontend. */
export const STORAGE_KEYS = {
  accessToken: "rip.auth.access",
  refreshToken: "rip.auth.refresh",
  accessExpiry: "rip.auth.expiry",
  theme: "rip.theme",
  activeProject: "rip.project.active",
} as const;
