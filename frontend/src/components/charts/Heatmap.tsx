import { useMemo } from "react";
import type { HeatmapReport } from "@/types/api";
import { cn } from "@/lib/utils";

/** Interpolate a blue→amber→red ramp for a normalized 0..1 intensity. */
function heatColor(t: number): string {
  if (t <= 0) return "transparent";
  const stops: [number, [number, number, number]][] = [
    [0, [30, 58, 138]],
    [0.4, [59, 130, 246]],
    [0.7, [245, 158, 11]],
    [1, [239, 68, 68]],
  ];
  let lo = stops[0];
  let hi = stops[stops.length - 1];
  for (let i = 0; i < stops.length - 1; i++) {
    if (t >= stops[i][0] && t <= stops[i + 1][0]) {
      lo = stops[i];
      hi = stops[i + 1];
      break;
    }
  }
  const span = hi[0] - lo[0] || 1;
  const f = (t - lo[0]) / span;
  const c = lo[1].map((v, i) => Math.round(v + (hi[1][i] - v) * f));
  return `rgba(${c[0]}, ${c[1]}, ${c[2]}, ${0.25 + 0.75 * t})`;
}

export function Heatmap({ report, className }: { report: HeatmapReport; className?: string }) {
  const { grid, cells, max_count } = report;

  const flat = useMemo(() => cells.flat(), [cells]);
  void flat;

  return (
    <div className={cn("space-y-3", className)}>
      <div
        className="zone-editor-canvas grid gap-px overflow-hidden rounded-md border border-border p-px"
        style={{ gridTemplateColumns: `repeat(${grid.cols}, minmax(0, 1fr))`, aspectRatio: `${grid.cols} / ${grid.rows}` }}
        role="img"
        aria-label={`Foot-traffic heatmap, ${grid.cols} by ${grid.rows} cells, peak ${max_count}`}
      >
        {cells.map((row, r) =>
          row.map((count, c) => {
            const t = max_count > 0 ? count / max_count : 0;
            return (
              <div
                key={`${r}-${c}`}
                className="transition-colors"
                style={{ backgroundColor: heatColor(t) }}
                title={`(${c}, ${r}): ${count}`}
              />
            );
          }),
        )}
      </div>
      <div className="flex items-center gap-2 text-xs text-muted-foreground">
        <span>Low</span>
        <div className="h-2 flex-1 rounded-full" style={{ background: "linear-gradient(to right, rgba(30,58,138,0.3), #3b82f6, #f59e0b, #ef4444)" }} />
        <span>High ({max_count})</span>
      </div>
    </div>
  );
}
