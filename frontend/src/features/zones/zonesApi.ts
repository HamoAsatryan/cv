import { api } from "@/lib/api/client";
import type { ZonePoint, ZoneResponse, ZoneSettings, ZoneType } from "@/types/api";

export function listZones(cameraId: string): Promise<ZoneResponse[]> {
  return api.get<ZoneResponse[]>("zones", "/zones", { query: { camera_id: cameraId } });
}

export function getZone(zoneId: string): Promise<ZoneResponse> {
  return api.get<ZoneResponse>("zones", `/zones/${zoneId}`);
}

export interface CreateZoneInput {
  camera_id: string;
  name: string;
  type: ZoneType;
  polygon: ZonePoint[];
  enabled?: boolean;
  settings?: Partial<ZoneSettings> | null;
}

export function createZone(input: CreateZoneInput): Promise<ZoneResponse> {
  return api.post<ZoneResponse>("zones", "/zones", input);
}

export interface UpdateZoneInput {
  name?: string;
  type?: ZoneType;
  polygon?: ZonePoint[];
  enabled?: boolean;
  settings?: Partial<ZoneSettings> | null;
}

export function updateZone(zoneId: string, input: UpdateZoneInput): Promise<ZoneResponse> {
  return api.patch<ZoneResponse>("zones", `/zones/${zoneId}`, input);
}

export function deleteZone(zoneId: string): Promise<void> {
  return api.del<void>("zones", `/zones/${zoneId}`);
}

export function enableZone(zoneId: string): Promise<ZoneResponse> {
  return api.post<ZoneResponse>("zones", `/zones/${zoneId}/enable`);
}

export function disableZone(zoneId: string): Promise<ZoneResponse> {
  return api.post<ZoneResponse>("zones", `/zones/${zoneId}/disable`);
}

export function cloneZone(zoneId: string, name?: string): Promise<ZoneResponse> {
  return api.post<ZoneResponse>("zones", `/zones/${zoneId}/clone`, name ? { name } : {});
}
