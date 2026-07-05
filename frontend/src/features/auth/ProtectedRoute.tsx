import { Navigate, Outlet, useLocation } from "react-router-dom";
import { LoadingState } from "@/components/common/states";
import { useAuth } from "./useAuth";

/** Gate that redirects unauthenticated users to the login page. */
export function ProtectedRoute() {
  const { isAuthenticated, isLoading } = useAuth();
  const location = useLocation();

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <LoadingState label="Restoring session…" />
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  return <Outlet />;
}
