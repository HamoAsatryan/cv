import { api } from "@/lib/api/client";
import { API } from "@/lib/config";
import { tokenStore } from "@/lib/api/tokenStore";
import type { CameraHealthResponse, CameraResponse, CameraSettings, CameraType } from "@/types/api";

export function listCameras(projectId: string): Promise<CameraResponse[]> {
  return api.get<CameraResponse[]>("cameras", "/cameras", { query: { project_id: projectId } });
}

export function getCamera(cameraId: string): Promise<CameraResponse> {
  return api.get<CameraResponse>("cameras", `/cameras/${cameraId}`);
}

export function getCameraHealth(cameraId: string): Promise<CameraHealthResponse> {
  return api.get<CameraHealthResponse>("cameras", `/cameras/${cameraId}/health`);
}

export interface CreateCameraInput {
  project_id: string;
  name: string;
  stream_url: string;
  type: CameraType;
  enabled?: boolean;
  settings?: Partial<CameraSettings> | null;
}

export function createCamera(input: CreateCameraInput): Promise<CameraResponse> {
  return api.post<CameraResponse>("cameras", "/cameras", input);
}

export interface UpdateCameraInput {
  name?: string;
  stream_url?: string;
  type?: CameraType;
  enabled?: boolean;
  settings?: Partial<CameraSettings> | null;
}

export function updateCamera(cameraId: string, input: UpdateCameraInput): Promise<CameraResponse> {
  return api.patch<CameraResponse>("cameras", `/cameras/${cameraId}`, input);
}

export function deleteCamera(cameraId: string): Promise<void> {
  return api.del<void>("cameras", `/cameras/${cameraId}`);
}

export function startCamera(cameraId: string): Promise<CameraResponse> {
  return api.post<CameraResponse>("cameras", `/cameras/${cameraId}/start`);
}

export function stopCamera(cameraId: string): Promise<CameraResponse> {
  return api.post<CameraResponse>("cameras", `/cameras/${cameraId}/stop`);
}

export function restartCamera(cameraId: string): Promise<CameraResponse> {
  return api.post<CameraResponse>("cameras", `/cameras/${cameraId}/restart`);
}

/**
 * Fetch a JPEG snapshot of a camera's current frame and return a blob object URL.
 *
 * The `<image>`/`<img>` tag cannot send the bearer token, so the frame is
 * fetched here with the Authorization header and wrapped in an object URL. The
 * caller is responsible for revoking the URL when it is no longer displayed.
 */
export async function fetchCameraSnapshotUrl(cameraId: string, signal?: AbortSignal): Promise<string> {
  const token = tokenStore.getAccess();
  const res = await fetch(`${API.cameras}/cameras/${cameraId}/snapshot`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    signal,
  });
  if (!res.ok) {
    throw new Error(`snapshot failed (${res.status})`);
  }
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}
