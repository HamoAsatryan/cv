import { describe, expect, it } from "vitest";
import { clamp01, distSq, midpoint, polygonArea, polygonCentroid, snapValue } from "./geometry";
import type { ZonePoint } from "@/types/api";

const unitSquare: ZonePoint[] = [
  { x: 0, y: 0 },
  { x: 1, y: 0 },
  { x: 1, y: 1 },
  { x: 0, y: 1 },
];

describe("polygonArea", () => {
  it("computes the area of a unit square", () => {
    expect(polygonArea(unitSquare)).toBeCloseTo(1, 6);
  });
  it("returns 0 for degenerate rings", () => {
    expect(polygonArea([{ x: 0, y: 0 }, { x: 1, y: 1 }])).toBe(0);
  });
});

describe("polygonCentroid", () => {
  it("finds the center of a square", () => {
    const c = polygonCentroid(unitSquare);
    expect(c.x).toBeCloseTo(0.5, 6);
    expect(c.y).toBeCloseTo(0.5, 6);
  });
});

describe("snapValue", () => {
  it("snaps to the nearest grid step when enabled", () => {
    expect(snapValue(0.13, 0.05, true)).toBeCloseTo(0.15, 6);
  });
  it("is a no-op when disabled", () => {
    expect(snapValue(0.13, 0.05, false)).toBe(0.13);
  });
});

describe("clamp01", () => {
  it("clamps to the [0,1] range", () => {
    expect(clamp01(-0.5)).toBe(0);
    expect(clamp01(1.5)).toBe(1);
    expect(clamp01(0.5)).toBe(0.5);
  });
});

describe("midpoint & distSq", () => {
  it("computes midpoints and squared distances", () => {
    expect(midpoint({ x: 0, y: 0 }, { x: 2, y: 4 })).toEqual({ x: 1, y: 2 });
    expect(distSq({ x: 0, y: 0 }, { x: 3, y: 4 })).toBe(25);
  });
});
