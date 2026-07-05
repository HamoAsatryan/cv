import { useAuth } from "./useAuth";

/**
 * Render children only for super admins.
 *
 * The JWT only carries `is_super_admin`; scoped roles (org/project) are not in
 * the token, so finer-grained gating is applied per-resource where the backend
 * exposes membership. This gate covers global, platform-wide capabilities.
 */
export function SuperAdminOnly({ children, fallback = null }: { children: React.ReactNode; fallback?: React.ReactNode }) {
  const { isSuperAdmin } = useAuth();
  return <>{isSuperAdmin ? children : fallback}</>;
}
