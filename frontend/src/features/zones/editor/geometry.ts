import type { ZonePoint } from "@/types/api";

/** Shoelace polygon area for a normalized ring (absolute value). */
export function polygonArea(points: ZonePoint[]): number {
  if (points.length < 3) return 0;
  let sum = 0;
  for (let i = 0; i < points.length; i++) {
    const a = points[i];
    const b = points[(i + 1) % points.length];
    sum += a.x * b.y - b.x * a.y;
  }
  return Math.abs(sum) / 2;
}

/** Centroid of a polygon; falls back to the vertex average for degenerate rings. */
export function polygonCentroid(points: ZonePoint[]): ZonePoint {
  if (points.length === 0) return { x: 0.5, y: 0.5 };
  let area = 0;
  let cx = 0;
  let cy = 0;
  for (let i = 0; i < points.length; i++) {
    const a = points[i];
    const b = points[(i + 1) % points.length];
    const cross = a.x * b.y - b.x * a.y;
    area += cross;
    cx += (a.x + b.x) * cross;
    cy += (a.y + b.y) * cross;
  }
  if (Math.abs(area) < 1e-9) {
    const avg = points.reduce((acc, p) => ({ x: acc.x + p.x, y: acc.y + p.y }), { x: 0, y: 0 });
    return { x: avg.x / points.length, y: avg.y / points.length };
  }
  area *= 0.5;
  return { x: cx / (6 * area), y: cy / (6 * area) };
}

/** Clamp a coordinate into the [0, 1] normalized range. */
export function clamp01(v: number): number {
  return Math.min(1, Math.max(0, v));
}

/** Snap a value to the nearest grid step when snapping is enabled. */
export function snapValue(v: number, step: number, enabled: boolean): number {
  if (!enabled || step <= 0) return v;
  return Math.round(v / step) * step;
}

/** Midpoint between two normalized points. */
export function midpoint(a: ZonePoint, b: ZonePoint): ZonePoint {
  return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
}

/** Squared distance in normalized space (cheap comparison). */
export function distSq(a: ZonePoint, b: ZonePoint): number {
  const dx = a.x - b.x;
  const dy = a.y - b.y;
  return dx * dx + dy * dy;
}
