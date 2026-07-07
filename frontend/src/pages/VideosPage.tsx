import { useCallback, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Activity,
  Film,
  LayoutDashboard,
  Lightbulb,
  Play,
  RotateCw,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { PageHeader } from "@/components/common/PageHeader";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { StatusBadge } from "@/components/common/StatusBadge";
import { StatCard } from "@/components/common/StatCard";
import { EmptyState, ErrorState, TableSkeleton } from "@/components/common/states";
import { NoProjectNotice } from "@/components/common/NoProjectNotice";
import { videoStatusLabels } from "@/lib/labels";
import { cn, formatDateTime, formatDuration, formatNumber, formatPercent, timeAgo } from "@/lib/utils";
import { useActiveProject } from "@/features/projects/useActiveProject";
import {
  useDeleteVideo,
  useUploadVideo,
  useVideoLifecycle,
  useVideoReport,
  useVideos,
  useVideoStatus,
} from "@/features/videos/queries";
import type { UploadedVideoResponse, VideoStatus } from "@/types/api";

const ACCEPTED = ".mp4,.mov,.avi";

type Tone = "success" | "warning" | "destructive" | "muted" | "default";

function toneForVideo(status: VideoStatus): Tone {
  switch (status) {
    case "completed":
      return "success";
    case "processing":
      return "default";
    case "uploaded":
      return "muted";
    case "failed":
      return "destructive";
    case "cancelled":
      return "warning";
    default:
      return "muted";
  }
}

export function VideosPage() {
  const { activeProjectId } = useActiveProject();
  const projectId = activeProjectId ?? "";
  const videos = useVideos(activeProjectId, 4000);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const selected = useMemo(
    () => videos.data?.find((v) => v.id === selectedId) ?? null,
    [videos.data, selectedId],
  );

  if (!activeProjectId) {
    return (
      <div className="space-y-6">
        <PageHeader title="Video Analysis" description="Upload and analyse recorded video files." />
        <NoProjectNotice />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Video Analysis"
        description="Upload a recorded file and run it through the real processing pipeline."
      />

      <UploadCard projectId={projectId} />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        <Card>
          <CardHeader>
            <CardTitle>Uploaded videos</CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            {videos.isLoading ? (
              <div className="p-4">
                <TableSkeleton />
              </div>
            ) : videos.isError ? (
              <div className="p-6">
                <ErrorState error={videos.error} onRetry={() => videos.refetch()} />
              </div>
            ) : (videos.data?.length ?? 0) === 0 ? (
              <div className="p-6">
                <EmptyState icon={Film} title="No videos yet" description="Upload an MP4, MOV, or AVI to begin." />
              </div>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>File</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead className="w-32">Progress</TableHead>
                    <TableHead>Uploaded</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {videos.data!.map((video) => (
                    <TableRow
                      key={video.id}
                      data-active={video.id === selectedId}
                      className={cn(
                        "cursor-pointer",
                        video.id === selectedId && "bg-muted/50",
                      )}
                      onClick={() => setSelectedId(video.id)}
                    >
                      <TableCell className="font-medium">{video.original_filename}</TableCell>
                      <TableCell>
                        <StatusBadge tone={toneForVideo(video.status)} label={videoStatusLabels[video.status]} />
                      </TableCell>
                      <TableCell>
                        <ProgressBar value={video.progress} />
                      </TableCell>
                      <TableCell className="text-muted-foreground">{timeAgo(video.created_at)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>

        {selected ? (
          <VideoDetail key={selected.id} video={selected} projectId={projectId} onDeleted={() => setSelectedId(null)} />
        ) : (
          <Card>
            <CardContent className="p-6">
              <EmptyState icon={Film} title="Select a video" description="Choose a video to see its status and report." />
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  );
}

function ProgressBar({ value }: { value: number }) {
  const pct = Math.round(Math.max(0, Math.min(1, value)) * 100);
  return (
    <div className="flex items-center gap-2">
      <div className="h-2 flex-1 overflow-hidden rounded-full bg-muted">
        <div className="h-full rounded-full bg-primary transition-all" style={{ width: `${pct}%` }} />
      </div>
      <span className="w-9 text-right text-xs tabular-nums text-muted-foreground">{pct}%</span>
    </div>
  );
}

function UploadCard({ projectId }: { projectId: string }) {
  const upload = useUploadVideo(projectId);
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);

  const doUpload = useCallback(
    (file: File) => {
      setProgress(0);
      upload.mutate(
        { projectId, file, onProgress: setProgress },
        { onSettled: () => setProgress(null) },
      );
    },
    [projectId, upload],
  );

  const onDrop = useCallback(
    (event: React.DragEvent<HTMLDivElement>) => {
      event.preventDefault();
      setDragging(false);
      const file = event.dataTransfer.files?.[0];
      if (file) doUpload(file);
    },
    [doUpload],
  );

  return (
    <Card>
      <CardContent className="p-4">
        <div
          role="button"
          tabIndex={0}
          aria-label="Upload video"
          onClick={() => inputRef.current?.click()}
          onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && inputRef.current?.click()}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={cn(
            "flex flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed p-8 text-center transition-colors",
            dragging ? "border-primary bg-primary/5" : "border-muted-foreground/25 hover:border-primary/50",
          )}
        >
          <Upload className="h-8 w-8 text-muted-foreground" aria-hidden />
          <div className="font-medium">Drag &amp; drop a video here, or click to browse</div>
          <div className="text-sm text-muted-foreground">Supports MP4, MOV and AVI files.</div>
          <input
            ref={inputRef}
            type="file"
            accept={ACCEPTED}
            className="hidden"
            aria-hidden
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) doUpload(file);
              e.target.value = "";
            }}
          />
        </div>
        {progress !== null && (
          <div className="mt-4">
            <div className="mb-1 text-sm text-muted-foreground">Uploading… {Math.round(progress * 100)}%</div>
            <ProgressBar value={progress} />
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function VideoDetail({
  video,
  projectId,
  onDeleted,
}: {
  video: UploadedVideoResponse;
  projectId: string;
  onDeleted: () => void;
}) {
  const isProcessing = video.status === "processing";
  const status = useVideoStatus(video.id, isProcessing ? 1500 : undefined);
  const lifecycle = useVideoLifecycle(projectId);
  const remove = useDeleteVideo(projectId);
  const live = status.data?.video ?? video;
  const canAnalyze = live.status !== "processing";

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between gap-2 space-y-0">
        <CardTitle className="truncate">{video.original_filename}</CardTitle>
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            disabled={lifecycle.isPending || !canAnalyze}
            onClick={() => lifecycle.mutate({ id: video.id, action: live.status === "uploaded" ? "start" : "restart" })}
          >
            {live.status === "uploaded" ? <Play className="h-4 w-4" /> : <RotateCw className="h-4 w-4" />}
            {live.status === "uploaded" ? "Analyze" : "Re-run"}
          </Button>
          {live.status === "processing" && (
            <Button
              size="sm"
              variant="outline"
              disabled={lifecycle.isPending}
              onClick={() => lifecycle.mutate({ id: video.id, action: "cancel" })}
            >
              <X className="h-4 w-4" /> Cancel
            </Button>
          )}
          <Button
            size="icon"
            variant="ghost"
            aria-label="Delete"
            disabled={remove.isPending}
            onClick={() => remove.mutate(video.id, { onSuccess: onDeleted })}
          >
            <Trash2 className="h-4 w-4" />
          </Button>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex items-center gap-3">
          <StatusBadge tone={toneForVideo(live.status)} label={videoStatusLabels[live.status]} />
          <div className="flex-1">
            <ProgressBar value={live.progress} />
          </div>
        </div>

        {live.last_error && <div className="rounded-md bg-destructive/10 p-2 text-sm text-destructive">{live.last_error}</div>}

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <StatCard label="Resolution" value={live.metadata.resolution} />
          <StatCard label="Duration" value={formatDuration(live.metadata.duration_seconds)} />
          <StatCard label="FPS" value={formatNumber(Math.round(live.metadata.fps))} />
          <StatCard label="Frames" value={formatNumber(live.metadata.frame_count)} />
          <StatCard label="Frames processed" value={formatNumber(status.data?.frames_processed ?? live.frames_processed)} />
          <StatCard label="Events" value={formatNumber(status.data?.events_published ?? live.events_published)} />
          <StatCard label="Uploaded" value={formatDateTime(live.created_at)} />
          <StatCard label="Completed" value={formatDateTime(live.completed_at)} />
        </div>

        <ProcessingLog video={live} isFetching={status.isFetching} />

        {live.status === "completed" && <ReportViewer videoId={video.id} />}
      </CardContent>
    </Card>
  );
}

function ProcessingLog({ video, isFetching }: { video: UploadedVideoResponse; isFetching: boolean }) {
  const lines: string[] = [];
  lines.push(`[${formatDateTime(video.created_at)}] uploaded "${video.original_filename}" (${video.metadata.resolution})`);
  if (video.started_at) lines.push(`[${formatDateTime(video.started_at)}] analysis started (source ${video.event_source})`);
  if (video.status === "processing")
    lines.push(`… processing ${formatNumber(video.frames_processed)} frames / ${formatNumber(video.events_published)} events (${formatPercent(video.progress)})`);
  if (video.status === "completed" && video.completed_at)
    lines.push(`[${formatDateTime(video.completed_at)}] completed: ${formatNumber(video.frames_processed)} frames, ${formatNumber(video.events_published)} events`);
  if (video.status === "failed") lines.push(`[${formatDateTime(video.completed_at)}] failed: ${video.last_error ?? "unknown error"}`);
  if (video.status === "cancelled" && video.completed_at) lines.push(`[${formatDateTime(video.completed_at)}] cancelled`);

  return (
    <div>
      <div className="mb-1 flex items-center gap-2 text-sm font-medium">
        Processing log{isFetching && <span className="text-xs text-muted-foreground">· refreshing…</span>}
      </div>
      <pre className="max-h-40 overflow-auto rounded-md bg-muted p-3 text-xs leading-relaxed">{lines.join("\n")}</pre>
    </div>
  );
}

function ReportViewer({ videoId }: { videoId: string }) {
  const navigate = useNavigate();
  const report = useVideoReport(videoId, true);

  if (report.isLoading) return <TableSkeleton />;
  if (report.isError) return <ErrorState error={report.error} onRetry={() => report.refetch()} />;
  if (!report.data) return null;

  const { dashboard, business, recommendations, runtime } = report.data;

  return (
    <div className="space-y-3 rounded-lg border p-4">
      <div className="font-medium">Analysis report</div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <StatCard label="Conversion" value={formatPercent(dashboard?.conversion?.conversion_rate)} />
        <StatCard label="Visitors" value={formatNumber(dashboard?.conversion?.visitors ?? null)} />
        <StatCard label="Findings" value={formatNumber(business?.results.length ?? 0)} />
        <StatCard label="Recommendations" value={formatNumber(recommendations?.recommendations.length ?? 0)} />
      </div>
      <div className="text-xs text-muted-foreground">
        Runtime: {formatNumber(runtime.frames_processed)} frames · {formatNumber(runtime.events_published)} events ·{" "}
        {formatDuration(runtime.duration_seconds)}
      </div>
      <div className="flex flex-wrap gap-2 pt-1">
        <Button size="sm" variant="outline" onClick={() => navigate("/")}>
          <LayoutDashboard className="h-4 w-4" /> Open Dashboard
        </Button>
        <Button size="sm" variant="outline" onClick={() => navigate("/recommendations")}>
          <Lightbulb className="h-4 w-4" /> Open Recommendations
        </Button>
        <Button size="sm" variant="outline" onClick={() => navigate("/analytics")}>
          <Activity className="h-4 w-4" /> Open Analytics
        </Button>
      </div>
    </div>
  );
}

export default VideosPage;
