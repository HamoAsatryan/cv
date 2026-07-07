import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "@/components/ui/sonner";
import { toErrorMessage } from "@/lib/api/errors";
import * as videosApi from "./videosApi";
import type { UploadVideoInput } from "./videosApi";

export const videoKeys = {
  list: (projectId: string) => ["videos", "list", projectId] as const,
  status: (videoId: string) => ["videos", "status", videoId] as const,
  report: (videoId: string) => ["videos", "report", videoId] as const,
};

export function useVideos(projectId: string | null, refetchMs?: number) {
  return useQuery({
    queryKey: videoKeys.list(projectId ?? ""),
    queryFn: () => videosApi.listVideos(projectId as string),
    enabled: !!projectId,
    refetchInterval: refetchMs,
  });
}

export function useVideoStatus(videoId: string | null, refetchMs?: number) {
  return useQuery({
    queryKey: videoKeys.status(videoId ?? ""),
    queryFn: () => videosApi.getVideoStatus(videoId as string),
    enabled: !!videoId,
    refetchInterval: refetchMs,
  });
}

export function useVideoReport(videoId: string | null, enabled: boolean) {
  return useQuery({
    queryKey: videoKeys.report(videoId ?? ""),
    queryFn: () => videosApi.getVideoReport(videoId as string),
    enabled: !!videoId && enabled,
  });
}

export function useUploadVideo(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: UploadVideoInput) => videosApi.uploadVideo(input),
    onSuccess: (video) => {
      toast.success(`Uploaded "${video.original_filename}"`);
      void qc.invalidateQueries({ queryKey: videoKeys.list(projectId) });
    },
    onError: (err) => toast.error("Upload failed", { description: toErrorMessage(err) }),
  });
}

type Lifecycle = "start" | "cancel" | "restart";
const lifecycleFn = {
  start: videosApi.startVideo,
  cancel: videosApi.cancelVideo,
  restart: videosApi.restartVideo,
} as const;

export function useVideoLifecycle(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, action }: { id: string; action: Lifecycle }) => lifecycleFn[action](id),
    onSuccess: (status, { action }) => {
      toast.success(`Analysis ${action}ed (${status.video.status})`);
      void qc.invalidateQueries({ queryKey: videoKeys.list(projectId) });
      void qc.invalidateQueries({ queryKey: videoKeys.status(status.video.id) });
    },
    onError: (err) => toast.error("Action failed", { description: toErrorMessage(err) }),
  });
}

export function useDeleteVideo(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (videoId: string) => videosApi.deleteVideo(videoId),
    onSuccess: () => {
      toast.success("Video deleted");
      void qc.invalidateQueries({ queryKey: videoKeys.list(projectId) });
    },
    onError: (err) => toast.error("Could not delete video", { description: toErrorMessage(err) }),
  });
}
