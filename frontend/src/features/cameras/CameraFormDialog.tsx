import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { FormField } from "@/components/common/FormField";
import { cameraTypeLabels } from "@/lib/labels";
import type { CameraResponse, CameraType } from "@/types/api";
import { cameraFormSchema, type CameraFormValues } from "./schemas";
import type { CreateCameraInput, UpdateCameraInput } from "./camerasApi";

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  projectId: string;
  camera?: CameraResponse | null;
  onCreate: (input: CreateCameraInput) => Promise<unknown>;
  onUpdate: (id: string, input: UpdateCameraInput) => Promise<unknown>;
}

export function CameraFormDialog({ open, onOpenChange, projectId, camera, onCreate, onUpdate }: Props) {
  const editing = !!camera;
  const form = useForm<CameraFormValues>({
    resolver: zodResolver(cameraFormSchema),
    defaultValues: {
      name: "",
      type: "rtsp",
      stream_url: "",
      enabled: true,
      fps: 25,
      width: 1920,
      height: 1080,
    },
  });

  useEffect(() => {
    if (!open) return;
    if (camera) {
      form.reset({
        name: camera.name,
        type: camera.type,
        stream_url: camera.stream_url,
        enabled: camera.is_enabled,
        fps: camera.settings.fps,
        width: camera.settings.resolution.width,
        height: camera.settings.resolution.height,
      });
    } else {
      form.reset({ name: "", type: "rtsp", stream_url: "", enabled: true, fps: 25, width: 1920, height: 1080 });
    }
  }, [open, camera, form]);

  const submit = form.handleSubmit(async (values) => {
    const settings = {
      fps: values.fps,
      resolution: { width: values.width, height: values.height },
    };
    if (editing && camera) {
      await onUpdate(camera.id, {
        name: values.name,
        type: values.type,
        stream_url: values.stream_url,
        enabled: values.enabled,
        settings,
      });
    } else {
      await onCreate({
        project_id: projectId,
        name: values.name,
        type: values.type,
        stream_url: values.stream_url,
        enabled: values.enabled,
        settings,
      });
    }
    onOpenChange(false);
  });

  const type = form.watch("type");
  const urlHint =
    type === "rtsp" ? "e.g. rtsp://user:pass@host:554/stream" : type === "video_file" ? "Path or URL to a video file" : "USB device index or path";

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{editing ? "Edit camera" : "Add camera"}</DialogTitle>
          <DialogDescription>
            {editing ? "Update stream settings for this camera." : "Register a new camera in this project."}
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-4" noValidate>
          <FormField label="Name" htmlFor="cam-name" error={form.formState.errors.name?.message}>
            <Input id="cam-name" {...form.register("name")} placeholder="Front entrance" />
          </FormField>

          <FormField label="Type" error={form.formState.errors.type?.message}>
            <Select value={type} onValueChange={(v) => form.setValue("type", v as CameraType, { shouldValidate: true })}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {(Object.keys(cameraTypeLabels) as CameraType[]).map((t) => (
                  <SelectItem key={t} value={t}>
                    {cameraTypeLabels[t]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </FormField>

          <FormField label="Stream URL" htmlFor="cam-url" error={form.formState.errors.stream_url?.message} hint={urlHint}>
            <Input id="cam-url" {...form.register("stream_url")} placeholder="rtsp://…" />
          </FormField>

          <div className="grid grid-cols-3 gap-3">
            <FormField label="FPS" htmlFor="cam-fps" error={form.formState.errors.fps?.message}>
              <Input id="cam-fps" type="number" {...form.register("fps")} />
            </FormField>
            <FormField label="Width" htmlFor="cam-w" error={form.formState.errors.width?.message}>
              <Input id="cam-w" type="number" {...form.register("width")} />
            </FormField>
            <FormField label="Height" htmlFor="cam-h" error={form.formState.errors.height?.message}>
              <Input id="cam-h" type="number" {...form.register("height")} />
            </FormField>
          </div>

          <div className="flex items-center justify-between rounded-md border border-border p-3">
            <div>
              <p className="text-sm font-medium">Enabled</p>
              <p className="text-xs text-muted-foreground">Disabled cameras cannot be started.</p>
            </div>
            <Switch checked={form.watch("enabled")} onCheckedChange={(v) => form.setValue("enabled", v)} />
          </div>

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={form.formState.isSubmitting}>
              {form.formState.isSubmitting && <Loader2 className="h-4 w-4 animate-spin" />}
              {editing ? "Save changes" : "Create camera"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
