import { useCallback, useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { STORAGE_KEYS } from "@/lib/config";
import { useAuth } from "@/features/auth/useAuth";
import { ActiveProjectContext } from "./project-context";
import { listProjects } from "./projectsApi";

export const projectsQueryKey = (organizationId?: string) => ["projects", organizationId ?? "mine"] as const;

export function ActiveProjectProvider({ children }: { children: React.ReactNode }) {
  const { isAuthenticated } = useAuth();
  const [activeProjectId, setActiveProjectIdState] = useState<string | null>(
    () => localStorage.getItem(STORAGE_KEYS.activeProject),
  );

  const { data: projects = [], isLoading } = useQuery({
    queryKey: projectsQueryKey(),
    queryFn: () => listProjects(),
    enabled: isAuthenticated,
  });

  const setActiveProjectId = useCallback((id: string | null) => {
    setActiveProjectIdState(id);
    if (id) localStorage.setItem(STORAGE_KEYS.activeProject, id);
    else localStorage.removeItem(STORAGE_KEYS.activeProject);
  }, []);

  // Default to the first project once loaded, or clear a stale selection.
  useEffect(() => {
    if (isLoading || projects.length === 0) return;
    const exists = activeProjectId && projects.some((p) => p.id === activeProjectId);
    if (!exists) setActiveProjectId(projects[0].id);
  }, [projects, isLoading, activeProjectId, setActiveProjectId]);

  const activeProject = useMemo(
    () => projects.find((p) => p.id === activeProjectId) ?? null,
    [projects, activeProjectId],
  );

  const value = useMemo(
    () => ({ activeProjectId, activeProject, projects, isLoading, setActiveProjectId }),
    [activeProjectId, activeProject, projects, isLoading, setActiveProjectId],
  );

  return <ActiveProjectContext.Provider value={value}>{children}</ActiveProjectContext.Provider>;
}
