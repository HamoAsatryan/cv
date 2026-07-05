import { useMemo } from "react";
import { MapContainer, Polygon, Tooltip } from "react-leaflet";
import L from "leaflet";
import type { ZoneResponse } from "@/types/api";
import { zoneTypeColors } from "@/lib/labels";

const SIZE = 1000;

/** Map normalized (x,y in 0..1) to CRS.Simple latlng, flipping y so up is up. */
function toLatLng(x: number, y: number): [number, number] {
  return [(1 - y) * SIZE, x * SIZE];
}

/**
 * Read-only Leaflet overview of a camera's zones in CRS.Simple space.
 * Complements the SVG editor with pannable/zoomable map interactions.
 */
export function LeafletZoneMap({ zones }: { zones: ZoneResponse[] }) {
  const bounds = useMemo<L.LatLngBoundsExpression>(
    () => [
      [0, 0],
      [SIZE, SIZE],
    ],
    [],
  );

  return (
    <MapContainer
      crs={L.CRS.Simple}
      bounds={bounds}
      maxBounds={bounds}
      minZoom={-2}
      zoomSnap={0.25}
      attributionControl={false}
      style={{ height: 420, width: "100%", background: "var(--muted)", borderRadius: 8 }}
    >
      {zones.map((z) => {
        const color = z.settings.color ?? zoneTypeColors[z.type];
        return (
          <Polygon
            key={z.id}
            positions={z.polygon.map((p) => toLatLng(p.x, p.y))}
            pathOptions={{
              color,
              weight: 2,
              fillOpacity: z.is_enabled ? 0.25 : 0.08,
              dashArray: z.is_enabled ? undefined : "4 3",
            }}
          >
            <Tooltip sticky>
              {z.name} · {z.type}
              {z.is_enabled ? "" : " (disabled)"}
            </Tooltip>
          </Polygon>
        );
      })}
    </MapContainer>
  );
}
