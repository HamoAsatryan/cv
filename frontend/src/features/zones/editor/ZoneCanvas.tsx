import { useCallback, useEffect, useRef, useState } from "react";
import type { ZonePoint, ZoneResponse } from "@/types/api";
import { cn } from "@/lib/utils";
import { zoneTypeColors } from "@/lib/labels";
import { clamp01, midpoint, snapValue } from "./geometry";

const VB_W = 1000;
const VB_H = 562; // 16:9

export type EditorMode = "view" | "draw" | "edit";

export interface ZoneCanvasProps {
  /** Existing zones drawn as context (dimmed unless it is the one being edited). */
  zones: ZoneResponse[];
  /** Id of the zone currently being edited, if any. */
  editingZoneId?: string | null;
  /** The draft polygon (normalized 0..1) shown/edited on top. */
  draft: ZonePoint[];
  onDraftChange: (points: ZonePoint[]) => void;
  mode: EditorMode;
  color?: string;
  snap?: boolean;
  gridStep?: number;
  /** Optional camera-frame image drawn behind the grid/zones. */
  backgroundUrl?: string | null;
}

interface ViewTransform {
  scale: number;
  tx: number;
  ty: number;
}

export function ZoneCanvas({
  zones,
  editingZoneId,
  draft,
  onDraftChange,
  mode,
  color = "#3b82f6",
  snap = true,
  gridStep = 0.02,
  backgroundUrl = null,
}: ZoneCanvasProps) {
  const svgRef = useRef<SVGSVGElement>(null);
  const gRef = useRef<SVGGElement>(null);
  const [view, setView] = useState<ViewTransform>({ scale: 1, tx: 0, ty: 0 });
  const [dragVertex, setDragVertex] = useState<number | null>(null);
  const [panStart, setPanStart] = useState<{ x: number; y: number; tx: number; ty: number } | null>(null);
  const [hoverPoint, setHoverPoint] = useState<ZonePoint | null>(null);

  /** Convert a pointer event to normalized [0,1] coordinates via the group CTM. */
  const toNormalized = useCallback((clientX: number, clientY: number): ZonePoint | null => {
    const svg = svgRef.current;
    const g = gRef.current;
    if (!svg || !g) return null;
    const ctm = g.getScreenCTM();
    if (!ctm) return null;
    const pt = svg.createSVGPoint();
    pt.x = clientX;
    pt.y = clientY;
    const local = pt.matrixTransform(ctm.inverse());
    return { x: local.x / VB_W, y: local.y / VB_H };
  }, []);

  const applySnap = useCallback(
    (p: ZonePoint): ZonePoint => ({
      x: clamp01(snapValue(p.x, gridStep, snap)),
      y: clamp01(snapValue(p.y, gridStep, snap)),
    }),
    [gridStep, snap],
  );

  // Wheel zoom centered on the pointer.
  const handleWheel = useCallback(
    (e: React.WheelEvent) => {
      e.preventDefault();
      const norm = toNormalized(e.clientX, e.clientY);
      if (!norm) return;
      const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
      setView((v) => {
        const scale = Math.min(8, Math.max(1, v.scale * factor));
        const ratio = scale / v.scale;
        // Keep the pointer's world position fixed while scaling.
        const px = norm.x * VB_W;
        const py = norm.y * VB_H;
        const tx = px - (px - v.tx) * ratio;
        const ty = py - (py - v.ty) * ratio;
        return scale === 1 ? { scale: 1, tx: 0, ty: 0 } : { scale, tx, ty };
      });
    },
    [toNormalized],
  );

  const handlePointerDown = useCallback(
    (e: React.PointerEvent) => {
      if (mode === "draw") {
        const norm = toNormalized(e.clientX, e.clientY);
        if (!norm) return;
        const snapped = applySnap(norm);
        // Close the ring by clicking near the first point.
        if (draft.length >= 3) {
          const first = draft[0];
          const dx = (first.x - snapped.x) * VB_W;
          const dy = (first.y - snapped.y) * VB_H;
          if (Math.hypot(dx, dy) < 14) return;
        }
        onDraftChange([...draft, snapped]);
        return;
      }
      // Middle button or space+drag → pan; also pan on empty background in view mode.
      if (e.button === 1 || (mode !== "edit" && e.button === 0)) {
        setPanStart({ x: e.clientX, y: e.clientY, tx: view.tx, ty: view.ty });
        (e.target as Element).setPointerCapture?.(e.pointerId);
      }
    },
    [mode, toNormalized, applySnap, draft, onDraftChange, view],
  );

  const handlePointerMove = useCallback(
    (e: React.PointerEvent) => {
      if (dragVertex !== null) {
        const norm = toNormalized(e.clientX, e.clientY);
        if (!norm) return;
        const snapped = applySnap(norm);
        const next = draft.map((p, i) => (i === dragVertex ? snapped : p));
        onDraftChange(next);
        return;
      }
      if (panStart) {
        const scale = view.scale;
        const svg = svgRef.current;
        if (!svg) return;
        const rect = svg.getBoundingClientRect();
        const dx = ((e.clientX - panStart.x) / rect.width) * VB_W;
        const dy = ((e.clientY - panStart.y) / rect.height) * VB_H;
        setView((v) => ({ ...v, tx: panStart.tx + dx * scale, ty: panStart.ty + dy * scale }));
        return;
      }
      if (mode === "draw") {
        const norm = toNormalized(e.clientX, e.clientY);
        if (norm) setHoverPoint(applySnap(norm));
      }
    },
    [dragVertex, panStart, view.scale, mode, toNormalized, applySnap, draft, onDraftChange],
  );

  const endInteraction = useCallback(() => {
    setDragVertex(null);
    setPanStart(null);
  }, []);

  // Delete selected-on-drag vertex with keyboard when editing.
  useEffect(() => {
    if (mode !== "edit") return;
    const handler = (e: KeyboardEvent) => {
      if ((e.key === "Backspace" || e.key === "Delete") && draft.length > 3 && dragVertex !== null) {
        onDraftChange(draft.filter((_, i) => i !== dragVertex));
        setDragVertex(null);
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [mode, draft, dragVertex, onDraftChange]);

  const insertVertex = useCallback(
    (index: number) => {
      const a = draft[index];
      const b = draft[(index + 1) % draft.length];
      const mid = applySnap(midpoint(a, b));
      const next = [...draft];
      next.splice(index + 1, 0, mid);
      onDraftChange(next);
    },
    [draft, applySnap, onDraftChange],
  );

  const toPixels = (p: ZonePoint) => ({ x: p.x * VB_W, y: p.y * VB_H });
  const pointsAttr = (pts: ZonePoint[]) => pts.map((p) => `${p.x * VB_W},${p.y * VB_H}`).join(" ");

  return (
    <div className="space-y-2">
      <svg
        ref={svgRef}
        viewBox={`0 0 ${VB_W} ${VB_H}`}
        className={cn(
          "zone-editor-canvas w-full touch-none select-none rounded-lg border border-border",
          mode === "draw" ? "cursor-crosshair" : panStart ? "cursor-grabbing" : "cursor-grab",
        )}
        onWheel={handleWheel}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={endInteraction}
        onPointerLeave={() => setHoverPoint(null)}
        role="application"
        aria-label="Zone polygon editor"
      >
        <g ref={gRef} transform={`translate(${view.tx} ${view.ty}) scale(${view.scale})`}>
          {/* Camera frame background (stretched to fill the viewbox so that
              normalized 0..1 coordinates map linearly to the frame). */}
          {backgroundUrl && (
            <image
              href={backgroundUrl}
              x={0}
              y={0}
              width={VB_W}
              height={VB_H}
              preserveAspectRatio="none"
            />
          )}

          {/* Reference grid */}
          <g opacity={backgroundUrl ? 0.25 : 0.5}>
            {Array.from({ length: 11 }).map((_, i) => (
              <line key={`v${i}`} x1={(i / 10) * VB_W} y1={0} x2={(i / 10) * VB_W} y2={VB_H} stroke="var(--border)" strokeWidth={0.5} />
            ))}
            {Array.from({ length: 7 }).map((_, i) => (
              <line key={`h${i}`} x1={0} y1={(i / 6) * VB_H} x2={VB_W} y2={(i / 6) * VB_H} stroke="var(--border)" strokeWidth={0.5} />
            ))}
          </g>

          {/* Existing zones as context */}
          {zones
            .filter((z) => z.id !== editingZoneId)
            .map((z) => {
              const fill = z.settings.color ?? zoneTypeColors[z.type];
              return (
                <polygon
                  key={z.id}
                  points={pointsAttr(z.polygon)}
                  fill={fill}
                  fillOpacity={z.is_enabled ? 0.12 : 0.05}
                  stroke={fill}
                  strokeOpacity={0.5}
                  strokeWidth={1.5}
                  strokeDasharray={z.is_enabled ? undefined : "4 3"}
                />
              );
            })}

          {/* Draft polygon */}
          {draft.length > 0 && (
            <>
              <polygon
                points={pointsAttr(draft)}
                fill={color}
                fillOpacity={0.2}
                stroke={color}
                strokeWidth={2}
              />
              {/* Edge insert handles */}
              {mode === "edit" &&
                draft.map((p, i) => {
                  const b = draft[(i + 1) % draft.length];
                  const mid = midpoint(p, b);
                  const px = toPixels(mid);
                  return (
                    <circle
                      key={`mid-${i}`}
                      cx={px.x}
                      cy={px.y}
                      r={4}
                      className="cursor-copy"
                      fill="var(--background)"
                      stroke={color}
                      strokeWidth={1.5}
                      onPointerDown={(e) => {
                        e.stopPropagation();
                        insertVertex(i);
                      }}
                    />
                  );
                })}
              {/* Vertices */}
              {draft.map((p, i) => {
                const px = toPixels(p);
                const active = dragVertex === i;
                return (
                  <circle
                    key={`v-${i}`}
                    cx={px.x}
                    cy={px.y}
                    r={active ? 8 : 6}
                    fill={active ? color : "var(--background)"}
                    stroke={color}
                    strokeWidth={2}
                    className={mode === "edit" ? "cursor-move" : ""}
                    onPointerDown={(e) => {
                      if (mode !== "edit") return;
                      e.stopPropagation();
                      setDragVertex(i);
                      (e.target as Element).setPointerCapture?.(e.pointerId);
                    }}
                  />
                );
              })}
            </>
          )}

          {/* Draw-mode preview segment */}
          {mode === "draw" && draft.length > 0 && hoverPoint && (
            <line
              x1={draft[draft.length - 1].x * VB_W}
              y1={draft[draft.length - 1].y * VB_H}
              x2={hoverPoint.x * VB_W}
              y2={hoverPoint.y * VB_H}
              stroke={color}
              strokeWidth={1.5}
              strokeDasharray="4 3"
            />
          )}
        </g>
      </svg>
    </div>
  );
}
