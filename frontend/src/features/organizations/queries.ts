import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "@/components/ui/sonner";
import { toErrorMessage } from "@/lib/api/errors";
import * as orgApi from "./organizationsApi";
import type { CreateOrganizationInput } from "./organizationsApi";

export const orgKeys = {
  list: ["organizations", "list"] as const,
  members: (id: string) => ["organizations", "members", id] as const,
};

export function useOrganizations() {
  return useQuery({ queryKey: orgKeys.list, queryFn: orgApi.listOrganizations });
}

export function useOrganizationMembers(id: string | null) {
  return useQuery({
    queryKey: orgKeys.members(id ?? ""),
    queryFn: () => orgApi.listOrganizationMembers(id as string),
    enabled: !!id,
  });
}

export function useCreateOrganization() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: CreateOrganizationInput) => orgApi.createOrganization(input),
    onSuccess: (org) => {
      toast.success(`Organization "${org.name}" created`);
      void qc.invalidateQueries({ queryKey: orgKeys.list });
    },
    onError: (err) => toast.error("Could not create organization", { description: toErrorMessage(err) }),
  });
}
