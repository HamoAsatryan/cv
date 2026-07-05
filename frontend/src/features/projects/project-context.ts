import { createContext } from "react";
import type { ProjectResponse } from "@/types/api";

export interface ActiveProjectContextValue {
  activeProjectId: string | null;
  activeProject: ProjectResponse | null;
  projects: ProjectResponse[];
  isLoading: boolean;
  setActiveProjectId: (id: string | null) => void;
}

export const ActiveProjectContext = createContext<ActiveProjectContextValue | null>(null);
