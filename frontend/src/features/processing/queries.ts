import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "@/components/ui/sonner";
import { toErrorMessage } from "@/lib/api/errors";
import * as processingApi from "./processingApi";
import type { CreateJobInput } from "./processingApi";

export const processingKeys = {
  list: (projectId: string, cameraId?: string) => ["processing", "list", projectId, cameraId ?? "all"] as const,
  status: (jobId: string) => ["processing", "status", jobId] as const,
};

export function useProcessingJobs(projectId: string | null, cameraId?: string, refetchMs?: number) {
  return useQuery({
    queryKey: processingKeys.list(projectId ?? "", cameraId),
    queryFn: () => processingApi.listJobs(projectId as string, cameraId),
    enabled: !!projectId,
    refetchInterval: refetchMs,
  });
}

export function useJobStatus(jobId: string | null, refetchMs?: number) {
  return useQuery({
    queryKey: processingKeys.status(jobId ?? ""),
    queryFn: () => processingApi.getJobStatus(jobId as string),
    enabled: !!jobId,
    refetchInterval: refetchMs,
  });
}

export function useCreateJob(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: CreateJobInput) => processingApi.createJob(input),
    onSuccess: (job) => {
      toast.success(`Job "${job.name}" created`);
      void qc.invalidateQueries({ queryKey: ["processing", "list", projectId] });
    },
    onError: (err) => toast.error("Could not create job", { description: toErrorMessage(err) }),
  });
}

type Lifecycle = "start" | "stop" | "restart";
const lifecycleFn = {
  start: processingApi.startJob,
  stop: processingApi.stopJob,
  restart: processingApi.restartJob,
} as const;

export function useJobLifecycle(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, action }: { id: string; action: Lifecycle }) => lifecycleFn[action](id),
    onSuccess: (status, { action }) => {
      toast.success(`Job ${action}${action === "stop" ? "ped" : "ed"} (${status.effective_state})`);
      void qc.invalidateQueries({ queryKey: ["processing", "list", projectId] });
      void qc.invalidateQueries({ queryKey: processingKeys.status(status.job.id) });
    },
    onError: (err) => toast.error("Action failed", { description: toErrorMessage(err) }),
  });
}
