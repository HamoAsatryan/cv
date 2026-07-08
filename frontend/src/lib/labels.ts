import type {
  CameraType,
  ProcessingState,
  ProfileName,
  Role,
  VideoStatus,
  ZoneType,
} from "@/types/api";

export const cameraTypeLabels: Record<CameraType, string> = {
  rtsp: "RTSP Stream",
  video_file: "Video File",
  usb: "USB Device",
};

export const zoneTypeLabels: Record<ZoneType, string> = {
  entry: "Entry",
  exit: "Exit",
  checkout: "Checkout",
  aisle: "Aisle",
  shelf: "Shelf",
  promotion: "Promotion",
  queue: "Queue",
  custom: "Custom",
};

export const profileLabels: Record<ProfileName, string> = {
  realtime: "Realtime",
  high_accuracy: "High Accuracy",
  low_latency: "Low Latency",
  offline_batch: "Offline Batch",
};

export const processingStateLabels: Record<ProcessingState, string> = {
  pending: "Pending",
  running: "Running",
  paused: "Paused",
  stopped: "Stopped",
  completed: "Completed",
  error: "Error",
};

export const videoStatusLabels: Record<VideoStatus, string> = {
  uploaded: "Uploaded",
  processing: "Processing",
  completed: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
};

export const roleLabels: Record<Role, string> = {
  super_admin: "Super Admin",
  org_admin: "Org Admin",
  manager: "Manager",
  operator: "Operator",
  viewer: "Viewer",
};

/** Deterministic color for a zone type, used for the editor and legends. */
export const zoneTypeColors: Record<ZoneType, string> = {
  entry: "#22c55e",
  exit: "#ef4444",
  checkout: "#3b82f6",
  aisle: "#a855f7",
  shelf: "#f59e0b",
  promotion: "#ec4899",
  queue: "#14b8a6",
  custom: "#64748b",
};
