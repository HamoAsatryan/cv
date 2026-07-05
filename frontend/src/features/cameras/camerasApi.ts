import { api } from "@/lib/api/client";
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
