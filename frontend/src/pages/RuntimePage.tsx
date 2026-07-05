import { Camera, Cpu, Play, Power, RotateCw, Square } from "lucide-react";
import { PageHeader } from "@/components/common/PageHeader";
import { StatCard } from "@/components/common/StatCard";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { StatusBadge, toneForStatus } from "@/components/common/StatusBadge";
import { ErrorState, LoadingState } from "@/components/common/states";
import { SuperAdminOnly } from "@/features/auth/RoleGate";
import { formatDateTime, formatNumber } from "@/lib/utils";
import { useRuntimeHealth, useRuntimeLifecycle, useRuntimeStatus } from "@/features/runtime/queries";

export function RuntimePage() {
  const status = useRuntimeStatus();
  const health = useRuntimeHealth();
  const lifecycle = useRuntimeLifecycle();

  return (
    <div className="space-y-6">
      <PageHeader
        title="Runtime"
        description="Control the platform runtime that drives cameras and processing."
        actions={
          <SuperAdminOnly
            fallback={<span className="text-xs text-muted-foreground">Super admin required for lifecycle control</span>}
          >
            <div className="flex gap-2">
              <Button
                variant="outline"
                disabled={lifecycle.isPending}
                onClick={() => lifecycle.mutate("start")}
              >
                <Play className="h-4 w-4" /> Start
              </Button>
              <Button
                variant="outline"
                disabled={lifecycle.isPending}
                onClick={() => lifecycle.mutate("restart")}
              >
                <RotateCw className="h-4 w-4" /> Restart
              </Button>
              <Button
                variant="destructive"
                disabled={lifecycle.isPending}
                onClick={() => lifecycle.mutate("stop")}
              >
                <Square className="h-4 w-4" /> Stop
              </Button>
            </div>
          </SuperAdminOnly>
        }
      />

      {status.isLoading ? (
        <LoadingState />
      ) : status.isError ? (
        <ErrorState error={status.error} onRetry={() => status.refetch()} />
      ) : status.data ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard
              label="Runtime"
              value={status.data.running ? "Running" : "Stopped"}
              icon={Power}
              tone={status.data.running ? "success" : "destructive"}
            />
            <StatCard
              label="Cameras"
              value={`${formatNumber(status.data.cameras_enabled)}/${formatNumber(status.data.cameras_total)}`}
              icon={Camera}
              hint="enabled / total"
            />
            <StatCard
              label="Jobs running"
              value={`${formatNumber(status.data.jobs_running)}/${formatNumber(status.data.jobs_total)}`}
              icon={Cpu}
              hint="running / total"
            />
            <StatCard
              label="Health"
              value={status.data.health.overall}
              tone={status.data.health.overall === "healthy" ? "success" : "warning"}
            />
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Component health</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {health.isLoading ? (
                <LoadingState className="py-6" />
              ) : health.isError ? (
                <ErrorState error={health.error} onRetry={() => health.refetch()} />
              ) : (health.data?.components.length ?? 0) === 0 ? (
                <p className="py-6 text-center text-sm text-muted-foreground">
                  No components reported (runtime may be stopped).
                </p>
              ) : (
                health.data!.components.map((c) => (
                  <div key={c.name} className="flex items-center justify-between rounded-md border border-border p-3">
                    <div>
                      <p className="text-sm font-medium capitalize">{c.name}</p>
                      <p className="text-xs text-muted-foreground">{c.detail}</p>
                    </div>
                    <div className="text-right">
                      <StatusBadge tone={toneForStatus(c.status)} label={c.status} />
                      <p className="mt-1 text-xs text-muted-foreground">{formatDateTime(c.checked_at)}</p>
                    </div>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </>
      ) : null}
    </div>
  );
}

export default RuntimePage;
