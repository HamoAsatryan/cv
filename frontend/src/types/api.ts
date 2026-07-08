/**
 * TypeScript mirrors of the backend REST contracts. Field names and enum values
 * match the wire format exactly (verified against the router/schema sources).
 */

// ── Identity ────────────────────────────────────────────────────────────────
export type Role = "super_admin" | "org_admin" | "manager" | "operator" | "viewer";
export type AccountStatus = "active" | "disabled" | "pending";

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

export interface UserResponse {
  id: string;
  email: string;
  full_name: string;
  status: AccountStatus;
  is_super_admin: boolean;
  created_at: string;
  updated_at: string;
}

export interface OrganizationResponse {
  id: string;
  name: string;
  slug: string;
  owner_id: string;
  settings: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface OrganizationMemberResponse {
  user_id: string;
  role: Role;
  created_at: string;
}

export interface ProjectResponse {
  id: string;
  organization_id: string;
  name: string;
  slug: string;
  is_active: boolean;
  settings: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface ProjectMemberResponse {
  user_id: string;
  role: Role;
  created_at: string;
}

// ── Platform: shared ──────────────────────────────────────────────────────────
export type Severity = "info" | "low" | "medium" | "high" | "critical";
export type ComponentHealth = "healthy" | "degraded" | "unavailable" | "disabled";
export type SystemStatusValue = "operational" | "degraded" | "unavailable";

export interface AnalyticsWindow {
  time_from: string | null;
  time_to: string | null;
  sources: string[];
}

// ── Health ────────────────────────────────────────────────────────────────────
export interface HealthResponse {
  status: "healthy" | "degraded" | "unavailable";
  version: string;
  api_version: string;
  platform_version: string;
  uptime_seconds: number;
  platform_running: boolean;
  storage: ComponentHealth;
  analytics: ComponentHealth;
}

export interface LiveResponse {
  status: string;
  uptime_seconds: number;
}

export interface ReadyResponse {
  ready: boolean;
  platform_running: boolean;
  storage: ComponentHealth;
  analytics: ComponentHealth;
}

// ── Analytics ────────────────────────────────────────────────────────────────
export interface ConversionReport {
  window: AnalyticsWindow;
  visitors: number;
  purchases: number;
  exits: number;
  conversion_rate: number;
  conversion_percentage: number;
}

export interface Percentile {
  percentile: number;
  value: number;
}

export interface SourceDwellTime {
  source: string;
  sample_count: number;
  total_seconds: number;
  average_seconds: number;
  minimum_seconds: number;
  maximum_seconds: number;
  median_seconds: number;
}

export interface DwellTimeReport {
  window: AnalyticsWindow;
  considered_events: number;
  sample_count: number;
  total_seconds: number;
  average_seconds: number;
  median_seconds: number;
  minimum_seconds: number;
  maximum_seconds: number;
  percentiles: Percentile[];
  per_source: SourceDwellTime[];
  is_empty: boolean;
}

export interface HeatmapGrid {
  min_x: number;
  min_y: number;
  max_x: number;
  max_y: number;
  cols: number;
  rows: number;
}

export interface HeatmapReport {
  grid: HeatmapGrid;
  window: AnalyticsWindow;
  cells: number[][];
  considered_events: number;
  positioned_events: number;
  max_count: number;
  total_count: number;
  is_empty: boolean;
}

export interface SourceZoneStatistics {
  source: string;
  event_count: number;
  visitor_count: number;
  purchase_count: number;
}

export interface ZoneStatistics {
  zone: string;
  event_count: number;
  visitor_count: number;
  purchase_count: number;
  utilization: number;
  utilization_percentage: number;
  per_source: SourceZoneStatistics[];
}

export interface ZoneReport {
  window: AnalyticsWindow;
  considered_events: number;
  zoned_events: number;
  zones: ZoneStatistics[];
  zone_names: string[];
  busiest_zone: string | null;
  is_empty: boolean;
}

export interface RealtimeSnapshot {
  captured_at: string;
  window: AnalyticsWindow;
  processed_events: number;
  considered_events: number;
  last_event_timestamp: string | null;
  uptime_seconds: number;
  events_per_second: number;
  visitor_count: number;
  purchase_count: number;
  exit_count: number;
  conversion_rate: number;
  conversion_percentage: number;
  zone_count: number;
  busiest_zone: string | null;
  is_empty: boolean;
  conversion: ConversionReport;
  zones: ZoneReport;
  dwell: DwellTimeReport;
}

// ── Dashboard ────────────────────────────────────────────────────────────────
export interface DashboardSnapshot {
  generated_at: string;
  window: AnalyticsWindow;
  refresh_interval_seconds: number;
  system_status: SystemStatusValue;
  storage_status: SystemStatusValue;
  analytics_status: SystemStatusValue;
  available_sections: string[];
  is_operational: boolean;
  conversion: ConversionReport | null;
  heatmap: HeatmapReport | null;
  dwell_time: DwellTimeReport | null;
  zones: ZoneReport | null;
  realtime: RealtimeSnapshot | null;
}

// ── Business ─────────────────────────────────────────────────────────────────
export type RuleCategory = "security" | "conversion" | "operations" | "experience" | "capacity" | "custom";

export interface RuleResult {
  rule_id: string;
  rule_name: string;
  category: RuleCategory;
  severity: Severity;
  message: string;
  created_at: string;
  window: AnalyticsWindow;
  subject: string | null;
  metrics: Record<string, number>;
  tags: string[];
}

export interface RuleEvaluation {
  window: AnalyticsWindow;
  evaluated_at: string;
  is_triggered: boolean;
  worst_severity: Severity | null;
  results: RuleResult[];
  executed_rule_ids: string[];
  skipped_rule_ids: string[];
  failed_rule_ids: string[];
}

// ── Recommendations ──────────────────────────────────────────────────────────
export type RecommendationCategory =
  | "staffing"
  | "checkout"
  | "security"
  | "layout"
  | "experience"
  | "conversion"
  | "monitoring"
  | "custom";

export interface SuggestedAction {
  action_id: string;
  description: string;
}

export interface Recommendation {
  recommendation_id: string;
  title: string;
  description: string;
  severity: Severity;
  priority: number;
  category: RecommendationCategory;
  confidence: number;
  rationale: string;
  supporting_rule_ids: string[];
  created_at: string;
  suggested_actions: SuggestedAction[];
  metadata: Record<string, string>;
}

export interface RecommendationReport {
  generated_at: string;
  is_empty: boolean;
  worst_severity: Severity | null;
  recommendations: Recommendation[];
  executed_provider_ids: string[];
  skipped_provider_ids: string[];
}

// ── System ────────────────────────────────────────────────────────────────────
export interface SubsystemToggle {
  storage: boolean;
  analytics: boolean;
  realtime: boolean;
  dashboard: boolean;
  business: boolean;
  recommendation: boolean;
}

export interface SystemInfo {
  name: string;
  description: string;
  api_version: string;
  platform_version: string;
  subsystems: SubsystemToggle;
}

export interface SystemStatus {
  platform_running: boolean;
  uptime_seconds: number;
  subsystems: SubsystemToggle;
}

// ── Cameras ──────────────────────────────────────────────────────────────────
export type CameraType = "rtsp" | "video_file" | "usb";
export type CameraStatus = "disabled" | "stopped" | "running" | "error";
export type HealthState = "healthy" | "degraded" | "unhealthy" | "unknown";

export interface Resolution {
  width: number;
  height: number;
}

export interface ReconnectPolicy {
  enabled: boolean;
  max_retries: number;
  backoff_seconds: number;
}

export interface CameraSettings {
  resolution: Resolution;
  fps: number;
  reconnect: ReconnectPolicy;
  timeout_seconds: number;
  metadata: Record<string, unknown>;
}

export interface CameraResponse {
  id: string;
  project_id: string;
  name: string;
  stream_url: string;
  type: CameraType;
  status: CameraStatus;
  is_enabled: boolean;
  event_source: string;
  settings: CameraSettings;
  last_error: string | null;
  last_started_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface CameraHealthResponse {
  camera_id: string;
  status: CameraStatus;
  state: HealthState;
  is_healthy: boolean;
  detail: string;
  checked_at: string;
  last_started_at: string | null;
  last_error: string | null;
}

// ── Zones ────────────────────────────────────────────────────────────────────
export type ZoneType = "entry" | "exit" | "checkout" | "aisle" | "shelf" | "promotion" | "queue" | "custom";
export type ZoneShape = "polygon";
export type ZoneStatus = "active" | "disabled";

export interface ZonePoint {
  x: number;
  y: number;
}

export interface ZoneSettings {
  color: string | null;
  priority: number;
  metadata: Record<string, unknown>;
}

export interface ZoneResponse {
  id: string;
  camera_id: string;
  name: string;
  type: ZoneType;
  shape: ZoneShape;
  status: ZoneStatus;
  is_enabled: boolean;
  zone_ref: string;
  polygon: ZonePoint[];
  settings: ZoneSettings;
  area: number;
  center: ZonePoint;
  created_at: string;
  updated_at: string;
}

// ── Processing ───────────────────────────────────────────────────────────────
export type ProcessingState = "pending" | "running" | "paused" | "stopped" | "completed" | "error";
export type ProfileName = "realtime" | "high_accuracy" | "low_latency" | "offline_batch";

export interface ProcessingProfile {
  name: ProfileName;
  target_fps: number;
  detection_interval: number;
  max_queue_size: number;
  batch_size: number;
  continuous: boolean;
  metadata: Record<string, unknown>;
}

export interface ProcessingJobResponse {
  id: string;
  camera_id: string;
  project_id: string;
  name: string;
  profile: ProcessingProfile;
  state: ProcessingState;
  is_active: boolean;
  event_source: string;
  last_error: string | null;
  last_started_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProcessingSession {
  session_id: string;
  state: ProcessingState;
  started_at: string | null;
  frames_processed: number;
  events_published: number;
  last_frame_at: string | null;
  last_error: string | null;
}

export interface ProcessingHealth {
  job_id: string;
  state: ProcessingState;
  health: HealthState;
  is_healthy: boolean;
  detail: string;
  checked_at: string;
  frames_processed: number;
  events_published: number;
  last_error: string | null;
}

export interface ProcessingStatusResponse {
  job: ProcessingJobResponse;
  session: ProcessingSession | null;
  health: ProcessingHealth;
  effective_state: ProcessingState;
}

// ── Runtime ──────────────────────────────────────────────────────────────────
export interface ComponentHealthReport {
  name: string;
  status: HealthState;
  detail: string;
  checked_at: string;
}

export interface HealthReport {
  overall: HealthState;
  checked_at: string;
  components: ComponentHealthReport[];
}

export interface RuntimeStatus {
  running: boolean;
  cameras_total: number;
  cameras_enabled: number;
  jobs_total: number;
  jobs_running: number;
  health: HealthReport;
}

// ── Video Analysis ────────────────────────────────────────────────────────────
export type VideoStatus = "uploaded" | "processing" | "completed" | "failed" | "cancelled";

export interface VideoMetadata {
  duration_seconds: number;
  fps: number;
  width: number;
  height: number;
  frame_count: number;
  resolution: string;
}

export interface UploadedVideoResponse {
  id: string;
  project_id: string;
  camera_id: string;
  job_id: string;
  original_filename: string;
  stored_filename: string;
  metadata: VideoMetadata;
  status: VideoStatus;
  progress: number;
  frames_processed: number;
  events_published: number;
  event_source: string;
  last_error: string | null;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface VideoAnalysisStatusResponse {
  video: UploadedVideoResponse;
  is_live: boolean;
  frames_processed: number;
  events_published: number;
  progress: number;
}

export interface RuntimeStatistics {
  status: VideoStatus;
  progress: number;
  frames_processed: number;
  events_published: number;
  frame_count: number;
  duration_seconds: number;
  fps: number;
  started_at: string | null;
  completed_at: string | null;
}

export interface VideoAnalysisReportResponse {
  video: UploadedVideoResponse;
  runtime: RuntimeStatistics;
  dashboard: DashboardSnapshot | null;
  business: RuleEvaluation | null;
  recommendations: RecommendationReport | null;
}
