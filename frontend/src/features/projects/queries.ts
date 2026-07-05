import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "@/components/ui/sonner";
import { toErrorMessage } from "@/lib/api/errors";
import type { ProjectResponse } from "@/types/api";
import * as projectsApi from "./projectsApi";
import type { CreateProjectInput } from "./projectsApi";
import { projectsQueryKey } from "./ActiveProjectProvider";

export function useCreateProject() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: CreateProjectInput) => projectsApi.createProject(input),
    onSuccess: (project) => {
      toast.success(`Project "${project.name}" created`);
      void qc.invalidateQueries({ queryKey: ["projects"] });
    },
    onError: (err) => toast.error("Could not create project", { description: toErrorMessage(err) }),
  });
}

export function useToggleProjectActive() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, active }: { id: string; active: boolean }) =>
      active ? projectsApi.activateProject(id) : projectsApi.deactivateProject(id),
    onMutate: async ({ id, active }) => {
      await qc.cancelQueries({ queryKey: projectsQueryKey() });
      const previous = qc.getQueryData<ProjectResponse[]>(projectsQueryKey());
      qc.setQueryData<ProjectResponse[]>(projectsQueryKey(), (old) =>
        old?.map((p) => (p.id === id ? { ...p, is_active: active } : p)),
      );
      return { previous };
    },
    onError: (err, _vars, ctx) => {
      if (ctx?.previous) qc.setQueryData(projectsQueryKey(), ctx.previous);
      toast.error("Could not update project", { description: toErrorMessage(err) });
    },
    onSuccess: (project) => toast.success(`Project ${project.is_active ? "activated" : "deactivated"}`),
    onSettled: () => void qc.invalidateQueries({ queryKey: ["projects"] }),
  });
}
