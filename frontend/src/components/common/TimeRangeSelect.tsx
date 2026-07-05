import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import type { WindowFilter } from "@/features/platform/platformApi";

export type RangePreset = "1h" | "24h" | "7d" | "30d" | "all";

const PRESET_HOURS: Record<RangePreset, number | null> = {
  "1h": 1,
  "24h": 24,
  "7d": 24 * 7,
  "30d": 24 * 30,
  all: null,
};

const PRESET_LABELS: Record<RangePreset, string> = {
  "1h": "Last hour",
  "24h": "Last 24 hours",
  "7d": "Last 7 days",
  "30d": "Last 30 days",
  all: "All time",
};

/** Convert a preset into an API window filter (time_from only, open-ended to now). */
export function presetToWindow(preset: RangePreset): WindowFilter {
  const hours = PRESET_HOURS[preset];
  if (hours == null) return {};
  const from = new Date(Date.now() - hours * 3600 * 1000);
  return { time_from: from.toISOString() };
}

export function TimeRangeSelect({
  value,
  onChange,
}: {
  value: RangePreset;
  onChange: (preset: RangePreset) => void;
}) {
  return (
    <Select value={value} onValueChange={(v) => onChange(v as RangePreset)}>
      <SelectTrigger className="w-40" aria-label="Time range">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {(Object.keys(PRESET_LABELS) as RangePreset[]).map((p) => (
          <SelectItem key={p} value={p}>
            {PRESET_LABELS[p]}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
