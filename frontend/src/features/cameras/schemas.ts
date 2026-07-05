import { z } from "zod";

export const cameraFormSchema = z
  .object({
    name: z.string().min(1, "Name is required").max(255),
    type: z.enum(["rtsp", "video_file", "usb"]),
    stream_url: z.string().min(1, "Stream URL is required").max(2048),
    enabled: z.boolean(),
    fps: z.coerce.number().int().positive("Must be > 0").max(240),
    width: z.coerce.number().int().positive(),
    height: z.coerce.number().int().positive(),
  })
  .refine((v) => v.type !== "rtsp" || v.stream_url.startsWith("rtsp://"), {
    message: "RTSP cameras require an rtsp:// URL",
    path: ["stream_url"],
  });

export type CameraFormValues = z.infer<typeof cameraFormSchema>;
