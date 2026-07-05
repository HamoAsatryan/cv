import { api } from "@/lib/api/client";
import type {
  ConversionReport,
  DashboardSnapshot,
  DwellTimeReport,
  HealthResponse,
  HeatmapReport,
  ReadyResponse,
  RealtimeSnapshot,
  RecommendationReport,
  RuleEvaluation,
  Severity,
  SystemInfo,
  SystemStatus,
  ZoneReport,
} from "@/types/api";

/** Common analytics window filter shared by most read-only endpoints. */
export interface WindowFilter {
  time_from?: string | null;
  time_to?: string | null;
  source?: string[];
}

function windowQuery(filter: WindowFilter | undefined) {
  if (!filter) return undefined;
  return {
    time_from: filter.time_from ?? undefined,
    time_to: filter.time_to ?? undefined,
    source: filter.source && filter.source.length > 0 ? filter.source : undefined,
  };
}

// The platform API is public (no auth) and GET-only.
const opts = { auth: false } as const;

export const platformApi = {
  health: () => api.get<HealthResponse>("platform", "/health", opts),
  ready: () => api.get<ReadyResponse>("platform", "/ready", opts),
  systemInfo: () => api.get<SystemInfo>("platform", "/system/info", opts),
  systemStatus: () => api.get<SystemStatus>("platform", "/system/status", opts),

  dashboard: (filter?: WindowFilter & { section?: string[] }) =>
    api.get<DashboardSnapshot>("platform", "/dashboard", {
      ...opts,
      query: {
        ...windowQuery(filter),
        section: filter?.section && filter.section.length > 0 ? filter.section : undefined,
      },
    }),

  conversion: (filter?: WindowFilter) =>
    api.get<ConversionReport>("platform", "/analytics/conversion", { ...opts, query: windowQuery(filter) }),

  dwell: (filter?: WindowFilter & { event_type?: string[]; percentile?: number[] }) =>
    api.get<DwellTimeReport>("platform", "/analytics/dwell", {
      ...opts,
      query: {
        ...windowQuery(filter),
        event_type: filter?.event_type?.length ? filter.event_type : undefined,
        percentile: filter?.percentile?.length ? filter.percentile : undefined,
      },
    }),

  heatmap: (filter?: WindowFilter & { cols?: number; rows?: number }) =>
    api.get<HeatmapReport>("platform", "/analytics/heatmap", {
      ...opts,
      query: {
        ...windowQuery(filter),
        cols: filter?.cols,
        rows: filter?.rows,
      },
    }),

  zones: (filter?: WindowFilter) =>
    api.get<ZoneReport>("platform", "/analytics/zones", { ...opts, query: windowQuery(filter) }),

  realtime: (filter?: WindowFilter) =>
    api.get<RealtimeSnapshot>("platform", "/analytics/realtime", { ...opts, query: windowQuery(filter) }),

  business: (filter?: WindowFilter & { rule_id?: string[] }) =>
    api.get<RuleEvaluation>("platform", "/business/evaluation", {
      ...opts,
      query: {
        ...windowQuery(filter),
        rule_id: filter?.rule_id?.length ? filter.rule_id : undefined,
      },
    }),

  recommendations: (filter?: WindowFilter) =>
    api.get<RecommendationReport>("platform", "/recommendations", { ...opts, query: windowQuery(filter) }),

  highPriorityRecommendations: (filter?: WindowFilter & { min_severity?: Severity }) =>
    api.get<RecommendationReport>("platform", "/recommendations/high-priority", {
      ...opts,
      query: { ...windowQuery(filter), min_severity: filter?.min_severity },
    }),
};
