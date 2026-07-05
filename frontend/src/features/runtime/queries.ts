import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "@/components/ui/sonner";
import { toErrorMessage } from "@/lib/api/errors";
import * as runtimeApi from "./runtimeApi";

export const runtimeKeys = {
  status: ["runtime", "status"] as const,
  health: ["runtime", "health"] as const,
};

export function useRuntimeStatus(refetchMs = 10_000) {
  return useQuery({
    queryKey: runtimeKeys.status,
    queryFn: runtimeApi.getRuntimeStatus,
    refetchInterval: refetchMs,
  });
}

export function useRuntimeHealth(refetchMs = 10_000) {
  return useQuery({
    queryKey: runtimeKeys.health,
    queryFn: runtimeApi.getRuntimeHealth,
    refetchInterval: refetchMs,
  });
}

type Lifecycle = "start" | "stop" | "restart";
const lifecycleFn = {
  start: runtimeApi.startRuntime,
  stop: runtimeApi.stopRuntime,
  restart: runtimeApi.restartRuntime,
} as const;

export function useRuntimeLifecycle() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (action: Lifecycle) => lifecycleFn[action](),
    onSuccess: (_data, action) => {
      toast.success(`Runtime ${action}${action === "stop" ? "ped" : "ed"}`);
      void qc.invalidateQueries({ queryKey: runtimeKeys.status });
      void qc.invalidateQueries({ queryKey: runtimeKeys.health });
    },
    onError: (err) => toast.error("Runtime action failed", { description: toErrorMessage(err) }),
  });
}
