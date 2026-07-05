import { api } from "@/lib/api/client";
import type { HealthReport, RuntimeStatus } from "@/types/api";

export function getRuntimeStatus(): Promise<RuntimeStatus> {
  return api.get<RuntimeStatus>("runtime", "/runtime");
}

export function getRuntimeHealth(): Promise<HealthReport> {
  return api.get<HealthReport>("runtime", "/runtime/health");
}

export function startRuntime(): Promise<RuntimeStatus> {
  return api.post<RuntimeStatus>("runtime", "/runtime/start");
}

export function stopRuntime(): Promise<RuntimeStatus> {
  return api.post<RuntimeStatus>("runtime", "/runtime/stop");
}

export function restartRuntime(): Promise<RuntimeStatus> {
  return api.post<RuntimeStatus>("runtime", "/runtime/restart");
}
