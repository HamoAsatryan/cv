import { api } from "@/lib/api/client";
import type { OrganizationMemberResponse, OrganizationResponse, Role } from "@/types/api";

export function listOrganizations(): Promise<OrganizationResponse[]> {
  return api.get<OrganizationResponse[]>("identity", "/organizations");
}

export function getOrganization(id: string): Promise<OrganizationResponse> {
  return api.get<OrganizationResponse>("identity", `/organizations/${id}`);
}

export function listOrganizationMembers(id: string): Promise<OrganizationMemberResponse[]> {
  return api.get<OrganizationMemberResponse[]>("identity", `/organizations/${id}/members`);
}

export interface CreateOrganizationInput {
  name: string;
  slug?: string | null;
}

export function createOrganization(input: CreateOrganizationInput): Promise<OrganizationResponse> {
  return api.post<OrganizationResponse>("identity", "/organizations", input);
}

export function addOrganizationMember(id: string, userId: string, role: Role): Promise<OrganizationMemberResponse> {
  return api.post<OrganizationMemberResponse>("identity", `/organizations/${id}/members`, {
    user_id: userId,
    role,
  });
}
