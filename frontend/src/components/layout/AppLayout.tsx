import { Outlet } from "react-router-dom";
import { ErrorBoundary } from "@/components/common/ErrorBoundary";
import { ActiveProjectProvider } from "@/features/projects/ActiveProjectProvider";
import { Sidebar } from "./Sidebar";
import { Topbar } from "./Topbar";

export function AppLayout() {
  return (
    <ActiveProjectProvider>
      <div className="flex min-h-screen bg-background">
        <Sidebar />
        <div className="flex min-w-0 flex-1 flex-col">
          <Topbar />
          <main className="flex-1 p-4 sm:p-6">
            <div className="mx-auto w-full max-w-7xl">
              <ErrorBoundary>
                <Outlet />
              </ErrorBoundary>
            </div>
          </main>
        </div>
      </div>
    </ActiveProjectProvider>
  );
}
