import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Cpu, Play, Plus, RotateCw, Square } from "lucide-react";
import { PageHeader } from "@/components/common/PageHeader";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { StatusBadge, toneForStatus } from "@/components/common/StatusBadge";
import { EmptyState, ErrorState, TableSkeleton } from "@/components/common/states";
import { NoProjectNotice } from "@/components/common/NoProjectNotice";
import { FormField } from "@/components/common/FormField";
import { processingStateLabels, profileLabels } from "@/lib/labels";
import { formatNumber, timeAgo } from "@/lib/utils";
import { useActiveProject } from "@/features/projects/useActiveProject";
import { useCameras } from "@/features/cameras/queries";
import { useCreateJob, useJobLifecycle, useProcessingJobs } from "@/features/processing/queries";
import type { CameraResponse, ProfileName } from "@/types/api";

const jobSchema = z.object({
  name: z.string().min(1, "Name is required").max(255),
  camera_id: z.string().min(1, "Select a camera"),
  profile: z.enum(["realtime", "high_accuracy", "low_latency", "offline_batch"]),
});
type JobFormValues = z.infer<typeof jobSchema>;

export function ProcessingPage() {
  const { activeProjectId } = useActiveProject();
  const projectId = activeProjectId ?? "";
  const jobs = useProcessingJobs(activeProjectId, undefined, 10_000);
  const cameras = useCameras(activeProjectId);
  const lifecycle = useJobLifecycle(projectId);
  const [createOpen, setCreateOpen] = useState(false);

  if (!activeProjectId) {
    return (
      <div className="space-y-6">
        <PageHeader title="Processing Jobs" description="Manage vision processing pipelines per camera." />
        <NoProjectNotice />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Processing Jobs"
        description="Vision pipelines that turn camera streams into analytics events."
        actions={
          <Button onClick={() => setCreateOpen(true)} disabled={(cameras.data?.length ?? 0) === 0}>
            <Plus className="h-4 w-4" /> New job
          </Button>
        }
      />

      <Card>
        <CardContent className="p-0">
          {jobs.isLoading ? (
            <div className="p-4">
              <TableSkeleton />
            </div>
          ) : jobs.isError ? (
            <div className="p-6">
              <ErrorState error={jobs.error} onRetry={() => jobs.refetch()} />
            </div>
          ) : (jobs.data?.length ?? 0) === 0 ? (
            <div className="p-6">
              <EmptyState icon={Cpu} title="No processing jobs" description="Create a job to start processing a camera." />
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Name</TableHead>
                  <TableHead>Profile</TableHead>
                  <TableHead>State</TableHead>
                  <TableHead>Started</TableHead>
                  <TableHead className="w-28 text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {jobs.data!.map((job) => (
                  <TableRow key={job.id}>
                    <TableCell>
                      <div className="font-medium">{job.name}</div>
                      {job.last_error && <div className="text-xs text-destructive">{job.last_error}</div>}
                    </TableCell>
                    <TableCell>
                      <Badge variant="secondary">{profileLabels[job.profile.name]}</Badge>
                    </TableCell>
                    <TableCell>
                      <StatusBadge tone={toneForStatus(job.state)} label={processingStateLabels[job.state]} />
                    </TableCell>
                    <TableCell className="text-muted-foreground">{timeAgo(job.last_started_at)}</TableCell>
                    <TableCell>
                      <div className="flex items-center justify-end gap-1">
                        {job.state === "running" ? (
                          <Button
                            variant="ghost"
                            size="icon"
                            aria-label="Stop"
                            disabled={lifecycle.isPending}
                            onClick={() => lifecycle.mutate({ id: job.id, action: "stop" })}
                          >
                            <Square className="h-4 w-4" />
                          </Button>
                        ) : (
                          <Button
                            variant="ghost"
                            size="icon"
                            aria-label="Start"
                            disabled={lifecycle.isPending}
                            onClick={() => lifecycle.mutate({ id: job.id, action: "start" })}
                          >
                            <Play className="h-4 w-4" />
                          </Button>
                        )}
                        <Button
                          variant="ghost"
                          size="icon"
                          aria-label="Restart"
                          disabled={lifecycle.isPending}
                          onClick={() => lifecycle.mutate({ id: job.id, action: "restart" })}
                        >
                          <RotateCw className="h-4 w-4" />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {jobs.data && jobs.data.length > 0 && (
        <p className="text-xs text-muted-foreground">
          {formatNumber(jobs.data.filter((j) => j.state === "running").length)} running ·{" "}
          {formatNumber(jobs.data.length)} total{jobs.isFetching ? " · refreshing…" : ""}
        </p>
      )}

      <CreateJobDialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        cameras={cameras.data ?? []}
        projectId={projectId}
      />
    </div>
  );
}

function CreateJobDialog({
  open,
  onOpenChange,
  cameras,
  projectId,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  cameras: CameraResponse[];
  projectId: string;
}) {
  const create = useCreateJob(projectId);
  const form = useForm<JobFormValues>({
    resolver: zodResolver(jobSchema),
    defaultValues: { name: "", camera_id: cameras[0]?.id ?? "", profile: "realtime" },
  });

  const submit = form.handleSubmit(async (values) => {
    await create.mutateAsync(values);
    onOpenChange(false);
    form.reset({ name: "", camera_id: cameras[0]?.id ?? "", profile: "realtime" });
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>New processing job</DialogTitle>
          <DialogDescription>Attach a processing pipeline to a camera.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-4" noValidate>
          <FormField label="Name" htmlFor="job-name" error={form.formState.errors.name?.message}>
            <Input id="job-name" {...form.register("name")} placeholder="Entrance counter" />
          </FormField>
          <FormField label="Camera" error={form.formState.errors.camera_id?.message}>
            <Select value={form.watch("camera_id")} onValueChange={(v) => form.setValue("camera_id", v, { shouldValidate: true })}>
              <SelectTrigger>
                <SelectValue placeholder="Select camera" />
              </SelectTrigger>
              <SelectContent>
                {cameras.map((c) => (
                  <SelectItem key={c.id} value={c.id}>
                    {c.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </FormField>
          <FormField label="Profile">
            <Select value={form.watch("profile")} onValueChange={(v) => form.setValue("profile", v as ProfileName)}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {(Object.keys(profileLabels) as ProfileName[]).map((p) => (
                  <SelectItem key={p} value={p}>
                    {profileLabels[p]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </FormField>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={form.formState.isSubmitting}>
              Create job
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export default ProcessingPage;
