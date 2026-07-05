import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "@/components/ui/sonner";
import { toErrorMessage } from "@/lib/api/errors";
import * as zonesApi from "./zonesApi";
import type { CreateZoneInput, UpdateZoneInput } from "./zonesApi";

export const zoneKeys = {
  list: (cameraId: string) => ["zones", "list", cameraId] as const,
};

export function useZones(cameraId: string | null) {
  return useQuery({
    queryKey: zoneKeys.list(cameraId ?? ""),
    queryFn: () => zonesApi.listZones(cameraId as string),
    enabled: !!cameraId,
  });
}

export function useCreateZone(cameraId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: CreateZoneInput) => zonesApi.createZone(input),
    onSuccess: (z) => {
      toast.success(`Zone "${z.name}" created`);
      void qc.invalidateQueries({ queryKey: zoneKeys.list(cameraId) });
    },
    onError: (err) => toast.error("Could not create zone", { description: toErrorMessage(err) }),
  });
}

export function useUpdateZone(cameraId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, input }: { id: string; input: UpdateZoneInput }) => zonesApi.updateZone(id, input),
    onSuccess: () => {
      toast.success("Zone updated");
      void qc.invalidateQueries({ queryKey: zoneKeys.list(cameraId) });
    },
    onError: (err) => toast.error("Could not update zone", { description: toErrorMessage(err) }),
  });
}

export function useDeleteZone(cameraId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => zonesApi.deleteZone(id),
    onSuccess: () => {
      toast.success("Zone deleted");
      void qc.invalidateQueries({ queryKey: zoneKeys.list(cameraId) });
    },
    onError: (err) => toast.error("Could not delete zone", { description: toErrorMessage(err) }),
  });
}

export function useToggleZone(cameraId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) =>
      enabled ? zonesApi.enableZone(id) : zonesApi.disableZone(id),
    onSuccess: (z) => {
      toast.success(`Zone ${z.is_enabled ? "enabled" : "disabled"}`);
      void qc.invalidateQueries({ queryKey: zoneKeys.list(cameraId) });
    },
    onError: (err) => toast.error("Could not update zone", { description: toErrorMessage(err) }),
  });
}

export function useCloneZone(cameraId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, name }: { id: string; name?: string }) => zonesApi.cloneZone(id, name),
    onSuccess: (z) => {
      toast.success(`Cloned to "${z.name}"`);
      void qc.invalidateQueries({ queryKey: zoneKeys.list(cameraId) });
    },
    onError: (err) => toast.error("Could not clone zone", { description: toErrorMessage(err) }),
  });
}
