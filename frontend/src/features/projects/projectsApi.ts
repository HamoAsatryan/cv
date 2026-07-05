import { api } from "@/lib/api/client";
import type { ProjectMemberResponse, ProjectResponse, Role } from "@/types/api";

export function listProjects(organizationId?: string): Promise<ProjectResponse[]> {
  return api.get<ProjectResponse[]>("identity", "/projects", {
    query: organizationId ? { organization_id: organizationId } : undefined,
  });
}

export function getProject(projectId: string): Promise<ProjectResponse> {
  return api.get<ProjectResponse>("identity", `/projects/${projectId}`);
}

export interface CreateProjectInput {
  organization_id: string;
  name: string;
  slug?: string | null;
  is_active?: boolean;
}

export function createProject(input: CreateProjectInput): Promise<ProjectResponse> {
  return api.post<ProjectResponse>("identity", "/projects", input);
}

export function activateProject(projectId: string): Promise<ProjectResponse> {
  return api.post<ProjectResponse>("identity", `/projects/${projectId}/activate`);
}

export function deactivateProject(projectId: string): Promise<ProjectResponse> {
  return api.post<ProjectResponse>("identity", `/projects/${projectId}/deactivate`);
}

export function addProjectMember(projectId: string, userId: string, role: Role): Promise<ProjectMemberResponse> {
  return api.post<ProjectMemberResponse>("identity", `/projects/${projectId}/members`, {
    user_id: userId,
    role,
  });
}
