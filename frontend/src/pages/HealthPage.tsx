import { Activity, Database, RefreshCw, Server } from "lucide-react";
import { PageHeader } from "@/components/common/PageHeader";
import { StatCard } from "@/components/common/StatCard";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { StatusBadge, toneForStatus } from "@/components/common/StatusBadge";
import { ErrorState, LoadingState } from "@/components/common/states";
import { formatDuration } from "@/lib/utils";
import { useHealth, useSystemInfo, useSystemStatus } from "@/features/platform/queries";
import type { SubsystemToggle } from "@/types/api";

export function HealthPage() {
  const health = useHealth(15_000);
  const info = useSystemInfo();
  const status = useSystemStatus(15_000);

  return (
    <div className="space-y-6">
      <PageHeader
        title="System Health"
        description="Liveness, subsystem status, and platform build information."
        actions={
          <Button
            variant="outline"
            size="icon"
            aria-label="Refresh"
            onClick={() => {
              void health.refetch();
              void status.refetch();
            }}
          >
            <RefreshCw className={`h-4 w-4 ${health.isFetching ? "animate-spin" : ""}`} />
          </Button>
        }
      />

      {health.isLoading ? (
        <LoadingState />
      ) : health.isError ? (
        <ErrorState error={health.error} onRetry={() => health.refetch()} />
      ) : health.data ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <StatCard
            label="Overall"
            value={health.data.status}
            icon={Activity}
            tone={health.data.status === "healthy" ? "success" : health.data.status === "degraded" ? "warning" : "destructive"}
          />
          <StatCard
            label="Storage"
            value={health.data.storage}
            icon={Database}
            tone={toneForStatus(health.data.storage) === "success" ? "success" : "warning"}
          />
          <StatCard
            label="Analytics"
            value={health.data.analytics}
            icon={Server}
            tone={toneForStatus(health.data.analytics) === "success" ? "success" : "warning"}
          />
          <StatCard label="Uptime" value={formatDuration(health.data.uptime_seconds)} />
        </div>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Subsystems</CardTitle>
          </CardHeader>
          <CardContent>
            {status.isLoading ? (
              <LoadingState className="py-6" />
            ) : status.isError ? (
              <ErrorState error={status.error} onRetry={() => status.refetch()} />
            ) : status.data ? (
              <SubsystemGrid toggles={status.data.subsystems} running={status.data.platform_running} />
            ) : null}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Build information</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            {info.isLoading ? (
              <LoadingState className="py-6" />
            ) : info.isError ? (
              <ErrorState error={info.error} onRetry={() => info.refetch()} />
            ) : info.data ? (
              <>
                <Row label="Name" value={info.data.name} />
                <Row label="Description" value={info.data.description} />
                <Row label="API version" value={info.data.api_version} />
                <Row label="Platform version" value={info.data.platform_version} />
              </>
            ) : null}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function SubsystemGrid({ toggles, running }: { toggles: SubsystemToggle; running: boolean }) {
  const entries = Object.entries(toggles) as [keyof SubsystemToggle, boolean][];
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <span className="text-sm text-muted-foreground">Platform</span>
        <StatusBadge tone={running ? "success" : "destructive"} label={running ? "Running" : "Stopped"} />
      </div>
      <div className="grid grid-cols-2 gap-2">
        {entries.map(([key, enabled]) => (
          <div key={key} className="flex items-center justify-between rounded-md border border-border px-3 py-2 text-sm">
            <span className="capitalize">{key}</span>
            <Badge variant={enabled ? "success" : "muted"}>{enabled ? "On" : "Off"}</Badge>
          </div>
        ))}
      </div>
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-start justify-between gap-4">
      <span className="text-muted-foreground">{label}</span>
      <span className="text-right font-medium">{value}</span>
    </div>
  );
}

export default HealthPage;
