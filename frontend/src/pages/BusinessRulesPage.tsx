import { useMemo, useState } from "react";
import { CheckCircle2, CircleSlash, ShieldAlert, XCircle } from "lucide-react";
import { PageHeader } from "@/components/common/PageHeader";
import { StatCard } from "@/components/common/StatCard";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { SeverityBadge } from "@/components/common/SeverityBadge";
import { EmptyState, ErrorState, LoadingState } from "@/components/common/states";
import { TimeRangeSelect, presetToWindow, type RangePreset } from "@/components/common/TimeRangeSelect";
import { timeAgo } from "@/lib/utils";
import { useBusinessEvaluation } from "@/features/platform/queries";

export function BusinessRulesPage() {
  const [range, setRange] = useState<RangePreset>("24h");
  const filter = useMemo(() => presetToWindow(range), [range]);
  const { data, isLoading, isError, error, refetch } = useBusinessEvaluation(filter);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Business Rules"
        description="Rule evaluation results, execution history, and failures."
        actions={<TimeRangeSelect value={range} onChange={setRange} />}
      />

      {isLoading ? (
        <LoadingState />
      ) : isError ? (
        <ErrorState error={error} onRetry={refetch} />
      ) : !data ? null : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Triggered" value={data.results.length} icon={ShieldAlert} tone="warning" />
            <StatCard label="Executed" value={data.executed_rule_ids.length} icon={CheckCircle2} tone="success" />
            <StatCard label="Skipped" value={data.skipped_rule_ids.length} icon={CircleSlash} />
            <StatCard label="Failed" value={data.failed_rule_ids.length} icon={XCircle} tone="destructive" />
          </div>

          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-muted-foreground">Overall:</span>
            {data.is_triggered ? (
              <Badge variant="warning">Rules triggered</Badge>
            ) : (
              <Badge variant="success">All clear</Badge>
            )}
            <span className="text-muted-foreground">Worst severity:</span>
            <SeverityBadge severity={data.worst_severity} />
            <span className="text-muted-foreground">· evaluated {timeAgo(data.evaluated_at)}</span>
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Triggered rules</CardTitle>
            </CardHeader>
            <CardContent className="p-0">
              {data.results.length === 0 ? (
                <div className="p-6">
                  <EmptyState icon={CheckCircle2} title="No rules triggered" description="Everything is within thresholds for this window." />
                </div>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Rule</TableHead>
                      <TableHead>Category</TableHead>
                      <TableHead>Severity</TableHead>
                      <TableHead>Message</TableHead>
                      <TableHead>Subject</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.results.map((r) => (
                      <TableRow key={r.rule_id}>
                        <TableCell className="font-medium">{r.rule_name}</TableCell>
                        <TableCell>
                          <Badge variant="secondary">{r.category}</Badge>
                        </TableCell>
                        <TableCell>
                          <SeverityBadge severity={r.severity} />
                        </TableCell>
                        <TableCell className="max-w-md text-muted-foreground">{r.message}</TableCell>
                        <TableCell className="text-muted-foreground">{r.subject ?? "—"}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>

          {(data.failed_rule_ids.length > 0 || data.skipped_rule_ids.length > 0) && (
            <div className="grid gap-4 sm:grid-cols-2">
              <IdListCard title="Failed rules" ids={data.failed_rule_ids} tone="destructive" />
              <IdListCard title="Skipped rules" ids={data.skipped_rule_ids} tone="muted" />
            </div>
          )}
        </>
      )}
    </div>
  );
}

function IdListCard({ title, ids, tone }: { title: string; ids: string[]; tone: "destructive" | "muted" }) {
  if (ids.length === 0) return null;
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base">{title}</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-wrap gap-2">
        {ids.map((id) => (
          <Badge key={id} variant={tone}>
            {id}
          </Badge>
        ))}
      </CardContent>
    </Card>
  );
}

export default BusinessRulesPage;
