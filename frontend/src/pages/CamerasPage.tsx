import { useState } from "react";
import { Link } from "react-router-dom";
import {
  Camera as CameraIcon,
  Map as MapIcon,
  MoreVertical,
  Pencil,
  Play,
  Plus,
  RotateCw,
  Square,
  Trash2,
} from "lucide-react";
import { PageHeader } from "@/components/common/PageHeader";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { StatusBadge, toneForStatus } from "@/components/common/StatusBadge";
import { ConfirmDialog } from "@/components/common/ConfirmDialog";
import { EmptyState, ErrorState, TableSkeleton } from "@/components/common/states";
import { NoProjectNotice } from "@/components/common/NoProjectNotice";
import { cameraTypeLabels } from "@/lib/labels";
import { timeAgo, truncate } from "@/lib/utils";
import { useActiveProject } from "@/features/projects/useActiveProject";
import {
  useCameraLifecycle,
  useCameras,
  useCreateCamera,
  useDeleteCamera,
  useUpdateCamera,
} from "@/features/cameras/queries";
import { CameraFormDialog } from "@/features/cameras/CameraFormDialog";
import type { CameraResponse } from "@/types/api";

export function CamerasPage() {
  const { activeProjectId } = useActiveProject();
  const projectId = activeProjectId ?? "";
  const cameras = useCameras(activeProjectId);

  const create = useCreateCamera(projectId);
  const update = useUpdateCamera(projectId);
  const remove = useDeleteCamera(projectId);
  const lifecycle = useCameraLifecycle(projectId);

  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<CameraResponse | null>(null);
  const [deleting, setDeleting] = useState<CameraResponse | null>(null);

  if (!activeProjectId) {
    return (
      <div className="space-y-6">
        <PageHeader title="Cameras" description="Manage the camera fleet for the active project." />
        <NoProjectNotice />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Cameras"
        description="Register cameras and control their live streams."
        actions={
          <Button
            onClick={() => {
              setEditing(null);
              setFormOpen(true);
            }}
          >
            <Plus className="h-4 w-4" /> Add camera
          </Button>
        }
      />

      <Card>
        <CardContent className="p-0">
          {cameras.isLoading ? (
            <div className="p-4">
              <TableSkeleton />
            </div>
          ) : cameras.isError ? (
            <div className="p-6">
              <ErrorState error={cameras.error} onRetry={() => cameras.refetch()} />
            </div>
          ) : (cameras.data?.length ?? 0) === 0 ? (
            <div className="p-6">
              <EmptyState
                icon={CameraIcon}
                title="No cameras yet"
                description="Add your first camera to start streaming and processing."
                action={
                  <Button
                    onClick={() => {
                      setEditing(null);
                      setFormOpen(true);
                    }}
                  >
                    <Plus className="h-4 w-4" /> Add camera
                  </Button>
                }
              />
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Name</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Stream</TableHead>
                  <TableHead>Started</TableHead>
                  <TableHead className="w-10" />
                </TableRow>
              </TableHeader>
              <TableBody>
                {cameras.data!.map((cam) => (
                  <TableRow key={cam.id}>
                    <TableCell>
                      <div className="font-medium">{cam.name}</div>
                      {cam.last_error && <div className="text-xs text-destructive">{truncate(cam.last_error, 48)}</div>}
                    </TableCell>
                    <TableCell className="text-muted-foreground">{cameraTypeLabels[cam.type]}</TableCell>
                    <TableCell>
                      <StatusBadge tone={toneForStatus(cam.status)} label={cam.status} />
                    </TableCell>
                    <TableCell className="max-w-[220px] truncate text-muted-foreground">{cam.stream_url}</TableCell>
                    <TableCell className="text-muted-foreground">{timeAgo(cam.last_started_at)}</TableCell>
                    <TableCell>
                      <div className="flex items-center justify-end gap-1">
                        {cam.status === "running" ? (
                          <Button
                            variant="ghost"
                            size="icon"
                            aria-label="Stop"
                            disabled={lifecycle.isPending}
                            onClick={() => lifecycle.mutate({ id: cam.id, action: "stop" })}
                          >
                            <Square className="h-4 w-4" />
                          </Button>
                        ) : (
                          <Button
                            variant="ghost"
                            size="icon"
                            aria-label="Start"
                            disabled={cam.status === "disabled" || lifecycle.isPending}
                            onClick={() => lifecycle.mutate({ id: cam.id, action: "start" })}
                          >
                            <Play className="h-4 w-4" />
                          </Button>
                        )}
                        <DropdownMenu>
                          <DropdownMenuTrigger asChild>
                            <Button variant="ghost" size="icon" aria-label="More actions">
                              <MoreVertical className="h-4 w-4" />
                            </Button>
                          </DropdownMenuTrigger>
                          <DropdownMenuContent align="end">
                            <DropdownMenuItem onClick={() => lifecycle.mutate({ id: cam.id, action: "restart" })}>
                              <RotateCw className="h-4 w-4" /> Restart
                            </DropdownMenuItem>
                            <DropdownMenuItem asChild>
                              <Link to={`/zones/${cam.id}`}>
                                <MapIcon className="h-4 w-4" /> Edit zones
                              </Link>
                            </DropdownMenuItem>
                            <DropdownMenuItem
                              onClick={() => {
                                setEditing(cam);
                                setFormOpen(true);
                              }}
                            >
                              <Pencil className="h-4 w-4" /> Edit
                            </DropdownMenuItem>
                            <DropdownMenuSeparator />
                            <DropdownMenuItem
                              className="text-destructive focus:text-destructive"
                              onClick={() => setDeleting(cam)}
                            >
                              <Trash2 className="h-4 w-4" /> Delete
                            </DropdownMenuItem>
                          </DropdownMenuContent>
                        </DropdownMenu>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <CameraFormDialog
        open={formOpen}
        onOpenChange={setFormOpen}
        projectId={projectId}
        camera={editing}
        onCreate={(input) => create.mutateAsync(input)}
        onUpdate={(id, input) => update.mutateAsync({ id, input })}
      />

      <ConfirmDialog
        open={!!deleting}
        onOpenChange={(o) => !o && setDeleting(null)}
        title={`Delete "${deleting?.name}"?`}
        description="This permanently removes the camera and its configuration. This cannot be undone."
        confirmLabel="Delete"
        destructive
        loading={remove.isPending}
        onConfirm={() => {
          if (deleting) remove.mutate(deleting.id, { onSuccess: () => setDeleting(null) });
        }}
      />
    </div>
  );
}

export default CamerasPage;
