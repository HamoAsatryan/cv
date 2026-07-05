import { useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { PageHeader } from "@/components/common/PageHeader";
import { StatCard } from "@/components/common/StatCard";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { ErrorState, LoadingState } from "@/components/common/states";
import { Heatmap } from "@/components/charts/Heatmap";
import { TimeRangeSelect, presetToWindow, type RangePreset } from "@/components/common/TimeRangeSelect";
import { CHART_COLORS, chartAxisProps, chartGridProps, tooltipStyle } from "@/components/charts/palette";
import { formatDuration, formatNumber, formatPercent, timeAgo } from "@/lib/utils";
import {
  useConversion,
  useDwell,
  useHeatmap,
  useRealtime,
  useZoneAnalytics,
} from "@/features/platform/queries";

export function AnalyticsPage() {
  const [range, setRange] = useState<RangePreset>("24h");
  const filter = useMemo(() => presetToWindow(range), [range]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Analytics"
        description="Conversion, heatmap, dwell time, zones, and the realtime stream."
        actions={<TimeRangeSelect value={range} onChange={setRange} />}
      />

      <Tabs defaultValue="conversion">
        <TabsList className="flex-wrap">
          <TabsTrigger value="conversion">Conversion</TabsTrigger>
          <TabsTrigger value="heatmap">Heatmap</TabsTrigger>
          <TabsTrigger value="dwell">Dwell Time</TabsTrigger>
          <TabsTrigger value="zones">Zones</TabsTrigger>
          <TabsTrigger value="realtime">Realtime</TabsTrigger>
        </TabsList>

        <TabsContent value="conversion">
          <ConversionTab filter={filter} />
        </TabsContent>
        <TabsContent value="heatmap">
          <HeatmapTab filter={filter} />
        </TabsContent>
        <TabsContent value="dwell">
          <DwellTab filter={filter} />
        </TabsContent>
        <TabsContent value="zones">
          <ZonesTab filter={filter} />
        </TabsContent>
        <TabsContent value="realtime">
          <RealtimeTab />
        </TabsContent>
      </Tabs>
    </div>
  );
}

function ConversionTab({ filter }: { filter: ReturnType<typeof presetToWindow> }) {
  const { data, isLoading, isError, error, refetch } = useConversion(filter);
  if (isLoading) return <LoadingState />;
  if (isError) return <ErrorState error={error} onRetry={refetch} />;
  if (!data) return null;

  const funnel = [
    { name: "Visitors", value: data.visitors },
    { name: "Purchases", value: data.purchases },
    { name: "Exits", value: data.exits },
  ];

  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Visitors" value={formatNumber(data.visitors)} />
        <StatCard label="Purchases" value={formatNumber(data.purchases)} tone="success" />
        <StatCard label="Exits" value={formatNumber(data.exits)} />
        <StatCard label="Conversion rate" value={formatPercent(data.conversion_rate)} tone="warning" />
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Conversion funnel</CardTitle>
        </CardHeader>
        <CardContent>
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={funnel} layout="vertical" margin={{ left: 24 }}>
              <CartesianGrid {...chartGridProps} horizontal={false} />
              <XAxis type="number" {...chartAxisProps} allowDecimals={false} />
              <YAxis type="category" dataKey="name" {...chartAxisProps} width={80} />
              <Tooltip {...tooltipStyle} cursor={{ fill: "var(--accent)", opacity: 0.4 }} />
              <Bar dataKey="value" radius={[0, 4, 4, 0]}>
                {funnel.map((_, i) => (
                  <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </CardContent>
      </Card>
    </div>
  );
}

function HeatmapTab({ filter }: { filter: ReturnType<typeof presetToWindow> }) {
  const { data, isLoading, isError, error, refetch } = useHeatmap({ ...filter, cols: 32, rows: 18 });
  if (isLoading) return <LoadingState />;
  if (isError) return <ErrorState error={error} onRetry={refetch} />;
  if (!data) return null;

  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard label="Considered events" value={formatNumber(data.considered_events)} />
        <StatCard label="Positioned events" value={formatNumber(data.positioned_events)} />
        <StatCard label="Peak cell" value={formatNumber(data.max_count)} tone="warning" />
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Foot-traffic heatmap</CardTitle>
        </CardHeader>
        <CardContent>
          {data.is_empty ? (
            <p className="py-12 text-center text-sm text-muted-foreground">No positioned events in this window.</p>
          ) : (
            <Heatmap report={data} />
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function DwellTab({ filter }: { filter: ReturnType<typeof presetToWindow> }) {
  const { data, isLoading, isError, error, refetch } = useDwell({ ...filter, percentile: [50, 90, 95, 99] });
  if (isLoading) return <LoadingState />;
  if (isError) return <ErrorState error={error} onRetry={refetch} />;
  if (!data) return null;

  const pctData = data.percentiles.map((p) => ({ name: `p${p.percentile}`, value: Number(p.value.toFixed(1)) }));

  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Average" value={formatDuration(data.average_seconds)} />
        <StatCard label="Median" value={formatDuration(data.median_seconds)} />
        <StatCard label="Max" value={formatDuration(data.maximum_seconds)} tone="warning" />
        <StatCard label="Samples" value={formatNumber(data.sample_count)} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Percentiles</CardTitle>
          </CardHeader>
          <CardContent>
            {pctData.length === 0 ? (
              <p className="py-12 text-center text-sm text-muted-foreground">No dwell samples.</p>
            ) : (
              <ResponsiveContainer width="100%" height={260}>
                <AreaChart data={pctData}>
                  <defs>
                    <linearGradient id="dwellFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor={CHART_COLORS[0]} stopOpacity={0.4} />
                      <stop offset="95%" stopColor={CHART_COLORS[0]} stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid {...chartGridProps} />
                  <XAxis dataKey="name" {...chartAxisProps} />
                  <YAxis {...chartAxisProps} unit="s" />
                  <Tooltip {...tooltipStyle} />
                  <Area type="monotone" dataKey="value" stroke={CHART_COLORS[0]} fill="url(#dwellFill)" />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>By source</CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Source</TableHead>
                  <TableHead className="text-right">Samples</TableHead>
                  <TableHead className="text-right">Avg</TableHead>
                  <TableHead className="text-right">Max</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.per_source.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={4} className="py-8 text-center text-muted-foreground">
                      No per-source data.
                    </TableCell>
                  </TableRow>
                ) : (
                  data.per_source.map((s) => (
                    <TableRow key={s.source}>
                      <TableCell className="font-medium">{s.source}</TableCell>
                      <TableCell className="text-right">{formatNumber(s.sample_count)}</TableCell>
                      <TableCell className="text-right">{formatDuration(s.average_seconds)}</TableCell>
                      <TableCell className="text-right">{formatDuration(s.maximum_seconds)}</TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function ZonesTab({ filter }: { filter: ReturnType<typeof presetToWindow> }) {
  const { data, isLoading, isError, error, refetch } = useZoneAnalytics(filter);
  if (isLoading) return <LoadingState />;
  if (isError) return <ErrorState error={error} onRetry={refetch} />;
  if (!data) return null;

  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard label="Zoned events" value={formatNumber(data.zoned_events)} />
        <StatCard label="Zones" value={formatNumber(data.zones.length)} />
        <StatCard label="Busiest" value={data.busiest_zone ?? "—"} tone="warning" />
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Zone breakdown</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Zone</TableHead>
                <TableHead className="text-right">Events</TableHead>
                <TableHead className="text-right">Visitors</TableHead>
                <TableHead className="text-right">Purchases</TableHead>
                <TableHead className="text-right">Utilization</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.zones.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={5} className="py-8 text-center text-muted-foreground">
                    No zone activity in this window.
                  </TableCell>
                </TableRow>
              ) : (
                data.zones.map((z) => (
                  <TableRow key={z.zone}>
                    <TableCell className="font-medium">{z.zone}</TableCell>
                    <TableCell className="text-right">{formatNumber(z.event_count)}</TableCell>
                    <TableCell className="text-right">{formatNumber(z.visitor_count)}</TableCell>
                    <TableCell className="text-right">{formatNumber(z.purchase_count)}</TableCell>
                    <TableCell className="text-right">{formatPercent(z.utilization)}</TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  );
}

function RealtimeTab() {
  const { data, isLoading, isError, error, refetch } = useRealtime({}, 5000);
  if (isLoading) return <LoadingState label="Connecting to realtime stream…" />;
  if (isError) return <ErrorState error={error} onRetry={refetch} />;
  if (!data) return null;

  const spark = data.zones.zones.slice(0, 10).map((z) => ({ name: z.zone, value: z.event_count }));

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <span className="relative flex h-2.5 w-2.5">
          <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-success opacity-75" />
          <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-success" />
        </span>
        Live · captured {timeAgo(data.captured_at)}
        <Badge variant="muted">{data.events_per_second.toFixed(2)} ev/s</Badge>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Visitors" value={formatNumber(data.visitor_count)} />
        <StatCard label="Purchases" value={formatNumber(data.purchase_count)} tone="success" />
        <StatCard label="Conversion" value={formatPercent(data.conversion_rate)} tone="warning" />
        <StatCard label="Processed" value={formatNumber(data.processed_events)} />
      </div>
      <Card>
        <CardHeader className="flex-row items-center justify-between space-y-0">
          <CardTitle>Live zone events</CardTitle>
          <Badge variant="muted">Busiest: {data.busiest_zone ?? "—"}</Badge>
        </CardHeader>
        <CardContent>
          {spark.length === 0 ? (
            <p className="py-12 text-center text-sm text-muted-foreground">Waiting for events…</p>
          ) : (
            <ResponsiveContainer width="100%" height={260}>
              <LineChart data={spark}>
                <CartesianGrid {...chartGridProps} />
                <XAxis dataKey="name" {...chartAxisProps} />
                <YAxis {...chartAxisProps} allowDecimals={false} />
                <Tooltip {...tooltipStyle} />
                <Line type="monotone" dataKey="value" stroke={CHART_COLORS[1]} strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export default AnalyticsPage;
