import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "@/components/ui/sonner";
import { toErrorMessage } from "@/lib/api/errors";
import type { CameraResponse } from "@/types/api";
import * as camerasApi from "./camerasApi";
import type { CreateCameraInput, UpdateCameraInput } from "./camerasApi";

export const cameraKeys = {
  list: (projectId: string) => ["cameras", "list", projectId] as const,
  health: (cameraId: string) => ["cameras", "health", cameraId] as const,
};

export function useCameras(projectId: string | null) {
  return useQuery({
    queryKey: cameraKeys.list(projectId ?? ""),
    queryFn: () => camerasApi.listCameras(projectId as string),
    enabled: !!projectId,
  });
}

export function useCameraHealth(cameraId: string | null, refetchMs?: number) {
  return useQuery({
    queryKey: cameraKeys.health(cameraId ?? ""),
    queryFn: () => camerasApi.getCameraHealth(cameraId as string),
    enabled: !!cameraId,
    refetchInterval: refetchMs,
  });
}

export function useCreateCamera(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: CreateCameraInput) => camerasApi.createCamera(input),
    onSuccess: (cam) => {
      toast.success(`Camera "${cam.name}" created`);
      void qc.invalidateQueries({ queryKey: cameraKeys.list(projectId) });
    },
    onError: (err) => toast.error("Could not create camera", { description: toErrorMessage(err) }),
  });
}

export function useUpdateCamera(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: UpdateCameraInput }) => camerasApi.updateCamera(id, input),
    onSuccess: () => {
      toast.success("Camera updated");
      void qc.invalidateQueries({ queryKey: cameraKeys.list(projectId) });
    },
    onError: (err) => toast.error("Could not update camera", { description: toErrorMessage(err) }),
  });
}

export function useDeleteCamera(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => camerasApi.deleteCamera(id),
    onSuccess: () => {
      toast.success("Camera deleted");
      void qc.invalidateQueries({ queryKey: cameraKeys.list(projectId) });
    },
    onError: (err) => toast.error("Could not delete camera", { description: toErrorMessage(err) }),
  });
}

type Lifecycle = "start" | "stop" | "restart";

const lifecycleFn: Record<Lifecycle, (id: string) => Promise<CameraResponse>> = {
  start: camerasApi.startCamera,
  stop: camerasApi.stopCamera,
  restart: camerasApi.restartCamera,
};

/** Lifecycle mutation with optimistic status update and rollback. */
export function useCameraLifecycle(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, action }: { id: string; action: Lifecycle }) => lifecycleFn[action](id),
    onMutate: async ({ id, action }) => {
      await qc.cancelQueries({ queryKey: cameraKeys.list(projectId) });
      const previous = qc.getQueryData<CameraResponse[]>(cameraKeys.list(projectId));
      const optimisticStatus = action === "stop" ? "stopped" : "running";
      qc.setQueryData<CameraResponse[]>(cameraKeys.list(projectId), (old) =>
        old?.map((c) => (c.id === id ? { ...c, status: optimisticStatus } : c)),
      );
      return { previous };
    },
    onError: (err, _vars, ctx) => {
      if (ctx?.previous) qc.setQueryData(cameraKeys.list(projectId), ctx.previous);
      toast.error("Action failed", { description: toErrorMessage(err) });
    },
    onSuccess: (cam, { action }) => {
      toast.success(`Camera ${action}${action === "stop" ? "ped" : "ed"}: ${cam.name}`);
    },
    onSettled: () => void qc.invalidateQueries({ queryKey: cameraKeys.list(projectId) }),
  });
}
