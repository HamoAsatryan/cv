import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  Camera,
  Cpu,
  DollarSign,
  Gauge,
  RefreshCw,
  ShoppingCart,
  Users,
} from "lucide-react";
import { PageHeader } from "@/components/common/PageHeader";
import { StatCard } from "@/components/common/StatCard";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { StatusBadge, toneForStatus } from "@/components/common/StatusBadge";
import { ErrorState, LoadingState } from "@/components/common/states";
import { TimeRangeSelect, presetToWindow, type RangePreset } from "@/components/common/TimeRangeSelect";
import { CHART_COLORS, chartAxisProps, chartGridProps, tooltipStyle } from "@/components/charts/palette";
import { formatNumber, formatPercent } from "@/lib/utils";
import { useDashboard, useHealth } from "@/features/platform/queries";
import { useActiveProject } from "@/features/projects/useActiveProject";
import { useCameras } from "@/features/cameras/queries";
import { useProcessingJobs } from "@/features/processing/queries";

export function DashboardPage() {
  const [range, setRange] = useState<RangePreset>("24h");
  const filter = useMemo(() => presetToWindow(range), [range]);
  const { activeProjectId } = useActiveProject();

  const dashboard = useDashboard(filter, 15_000);
  const health = useHealth(30_000);
  const cameras = useCameras(activeProjectId);
  const jobs = useProcessingJobs(activeProjectId, undefined, 15_000);

  const snapshot = dashboard.data;
  const conversion = snapshot?.conversion ?? snapshot?.realtime?.conversion ?? null;
  const zones = snapshot?.zones ?? snapshot?.realtime?.zones ?? null;

  const zoneChartData = useMemo(
    () =>
      (zones?.zones ?? [])
        .slice()
        .sort((a, b) => b.event_count - a.event_count)
        .slice(0, 8)
        .map((z) => ({ name: z.zone, events: z.event_count, visitors: z.visitor_count })),
    [zones],
  );

  const cameraSummary = useMemo(() => {
    const list = cameras.data ?? [];
    return {
      total: list.length,
      running: list.filter((c) => c.status === "running").length,
      error: list.filter((c) => c.status === "error").length,
    };
  }, [cameras.data]);

  const jobSummary = useMemo(() => {
    const list = jobs.data ?? [];
    return {
      total: list.length,
      running: list.filter((j) => j.state === "running").length,
      error: list.filter((j) => j.state === "error").length,
    };
  }, [jobs.data]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Dashboard"
        description="Live operational overview across analytics, cameras, and processing."
        actions={
          <>
            <TimeRangeSelect value={range} onChange={setRange} />
            <Button variant="outline" size="icon" aria-label="Refresh" onClick={() => dashboard.refetch()}>
              <RefreshCw className={`h-4 w-4 ${dashboard.isFetching ? "animate-spin" : ""}`} />
            </Button>
          </>
        }
      />

      {dashboard.isLoading ? (
        <LoadingState label="Loading dashboard…" />
      ) : dashboard.isError ? (
        <ErrorState error={dashboard.error} onRetry={() => dashboard.refetch()} />
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Visitors" value={formatNumber(conversion?.visitors ?? 0)} icon={Users} />
            <StatCard
              label="Purchases"
              value={formatNumber(conversion?.purchases ?? 0)}
              icon={ShoppingCart}
              tone="success"
            />
            <StatCard
              label="Conversion"
              value={formatPercent(conversion?.conversion_rate ?? 0)}
              icon={DollarSign}
              tone="warning"
              hint={`${formatNumber(conversion?.exits ?? 0)} exits`}
            />
            <StatCard
              label="Events / sec"
              value={(snapshot?.realtime?.events_per_second ?? 0).toFixed(2)}
              icon={Activity}
              hint={snapshot?.realtime ? "Realtime stream" : "Realtime disabled"}
            />
          </div>

          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader className="flex-row items-center justify-between space-y-0">
                <CardTitle>Zone activity</CardTitle>
                <Badge variant="muted">{zones?.zones.length ?? 0} zones</Badge>
              </CardHeader>
              <CardContent>
                {zoneChartData.length === 0 ? (
                  <p className="py-12 text-center text-sm text-muted-foreground">No zone activity in this window.</p>
                ) : (
                  <ResponsiveContainer width="100%" height={280}>
                    <BarChart data={zoneChartData} margin={{ left: -16 }}>
                      <CartesianGrid {...chartGridProps} />
                      <XAxis dataKey="name" {...chartAxisProps} />
                      <YAxis {...chartAxisProps} allowDecimals={false} />
                      <Tooltip {...tooltipStyle} cursor={{ fill: "var(--accent)", opacity: 0.4 }} />
                      <Bar dataKey="events" radius={[4, 4, 0, 0]}>
                        {zoneChartData.map((_, i) => (
                          <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </CardContent>
            </Card>

            <div className="space-y-4">
              <Card>
                <CardHeader className="pb-3">
                  <CardTitle className="flex items-center gap-2 text-base">
                    <Gauge className="h-4 w-4" /> System health
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-3 text-sm">
                  {health.isLoading ? (
                    <LoadingState label="Checking…" className="py-6" />
                  ) : health.isError ? (
                    <p className="text-muted-foreground">Health endpoint unreachable.</p>
                  ) : health.data ? (
                    <>
                      <Row label="Overall">
                        <StatusBadge tone={toneForStatus(health.data.status)} label={health.data.status} />
                      </Row>
                      <Row label="Storage">
                        <StatusBadge tone={toneForStatus(health.data.storage)} label={health.data.storage} />
                      </Row>
                      <Row label="Analytics">
                        <StatusBadge tone={toneForStatus(health.data.analytics)} label={health.data.analytics} />
                      </Row>
                      <Row label="Platform">
                        <span className="text-muted-foreground">v{health.data.platform_version}</span>
                      </Row>
                    </>
                  ) : null}
                </CardContent>
              </Card>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="flex items-center gap-2 text-base">
                  <Camera className="h-4 w-4" /> Cameras
                </CardTitle>
              </CardHeader>
              <CardContent>
                {!activeProjectId ? (
                  <p className="text-sm text-muted-foreground">Select a project to see cameras.</p>
                ) : cameras.isLoading ? (
                  <LoadingState label="Loading cameras…" className="py-6" />
                ) : cameras.isError ? (
                  <p className="text-sm text-muted-foreground">Cameras service unreachable.</p>
                ) : (
                  <div className="flex items-center justify-between">
                    <div className="flex gap-6">
                      <Metric value={cameraSummary.running} label="Running" tone="text-success" />
                      <Metric value={cameraSummary.error} label="Error" tone="text-destructive" />
                      <Metric value={cameraSummary.total} label="Total" />
                    </div>
                    <Button variant="outline" size="sm" asChild>
                      <Link to="/cameras">Manage</Link>
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="flex items-center gap-2 text-base">
                  <Cpu className="h-4 w-4" /> Processing
                </CardTitle>
              </CardHeader>
              <CardContent>
                {!activeProjectId ? (
                  <p className="text-sm text-muted-foreground">Select a project to see jobs.</p>
                ) : jobs.isLoading ? (
                  <LoadingState label="Loading jobs…" className="py-6" />
                ) : jobs.isError ? (
                  <p className="text-sm text-muted-foreground">Processing service unreachable.</p>
                ) : (
                  <div className="flex items-center justify-between">
                    <div className="flex gap-6">
                      <Metric value={jobSummary.running} label="Running" tone="text-success" />
                      <Metric value={jobSummary.error} label="Error" tone="text-destructive" />
                      <Metric value={jobSummary.total} label="Total" />
                    </div>
                    <Button variant="outline" size="sm" asChild>
                      <Link to="/processing">Manage</Link>
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between">
      <span className="text-muted-foreground">{label}</span>
      {children}
    </div>
  );
}

function Metric({ value, label, tone }: { value: number; label: string; tone?: string }) {
  return (
    <div>
      <p className={`text-2xl font-semibold ${tone ?? ""}`}>{value}</p>
      <p className="text-xs text-muted-foreground">{label}</p>
    </div>
  );
}

export default DashboardPage;
