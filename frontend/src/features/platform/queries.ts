import { useQuery } from "@tanstack/react-query";
import { platformApi, type WindowFilter } from "./platformApi";

export const platformKeys = {
  health: ["platform", "health"] as const,
  ready: ["platform", "ready"] as const,
  systemInfo: ["platform", "system", "info"] as const,
  systemStatus: ["platform", "system", "status"] as const,
  dashboard: (f?: object) => ["platform", "dashboard", f ?? null] as const,
  conversion: (f?: object) => ["platform", "conversion", f ?? null] as const,
  dwell: (f?: object) => ["platform", "dwell", f ?? null] as const,
  heatmap: (f?: object) => ["platform", "heatmap", f ?? null] as const,
  zones: (f?: object) => ["platform", "zones", f ?? null] as const,
  realtime: (f?: object) => ["platform", "realtime", f ?? null] as const,
  business: (f?: object) => ["platform", "business", f ?? null] as const,
  recommendations: (f?: object) => ["platform", "recommendations", f ?? null] as const,
};

export function useHealth(refetchMs?: number) {
  return useQuery({
    queryKey: platformKeys.health,
    queryFn: platformApi.health,
    refetchInterval: refetchMs,
  });
}

export function useSystemInfo() {
  return useQuery({ queryKey: platformKeys.systemInfo, queryFn: platformApi.systemInfo });
}

export function useSystemStatus(refetchMs?: number) {
  return useQuery({
    queryKey: platformKeys.systemStatus,
    queryFn: platformApi.systemStatus,
    refetchInterval: refetchMs,
  });
}

export function useDashboard(filter?: WindowFilter & { section?: string[] }, refetchMs?: number) {
  return useQuery({
    queryKey: platformKeys.dashboard(filter),
    queryFn: () => platformApi.dashboard(filter),
    refetchInterval: refetchMs,
  });
}

export function useConversion(filter?: WindowFilter) {
  return useQuery({ queryKey: platformKeys.conversion(filter), queryFn: () => platformApi.conversion(filter) });
}

export function useDwell(filter?: WindowFilter & { percentile?: number[] }) {
  return useQuery({ queryKey: platformKeys.dwell(filter), queryFn: () => platformApi.dwell(filter) });
}

export function useHeatmap(filter?: WindowFilter & { cols?: number; rows?: number }) {
  return useQuery({ queryKey: platformKeys.heatmap(filter), queryFn: () => platformApi.heatmap(filter) });
}

export function useZoneAnalytics(filter?: WindowFilter) {
  return useQuery({ queryKey: platformKeys.zones(filter), queryFn: () => platformApi.zones(filter) });
}

export function useRealtime(filter?: WindowFilter, refetchMs = 5000) {
  return useQuery({
    queryKey: platformKeys.realtime(filter),
    queryFn: () => platformApi.realtime(filter),
    refetchInterval: refetchMs,
  });
}

export function useBusinessEvaluation(filter?: WindowFilter & { rule_id?: string[] }) {
  return useQuery({ queryKey: platformKeys.business(filter), queryFn: () => platformApi.business(filter) });
}

export function useRecommendations(filter?: WindowFilter) {
  return useQuery({
    queryKey: platformKeys.recommendations(filter),
    queryFn: () => platformApi.recommendations(filter),
  });
}
