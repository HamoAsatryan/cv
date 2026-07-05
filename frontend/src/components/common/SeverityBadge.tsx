import { Badge, type BadgeProps } from "@/components/ui/badge";
import type { Severity } from "@/types/api";

const map: Record<Severity, { variant: BadgeProps["variant"]; label: string }> = {
  info: { variant: "muted", label: "Info" },
  low: { variant: "secondary", label: "Low" },
  medium: { variant: "warning", label: "Medium" },
  high: { variant: "warning", label: "High" },
  critical: { variant: "destructive", label: "Critical" },
};

export function SeverityBadge({ severity }: { severity: Severity | null | undefined }) {
  if (!severity) return <Badge variant="muted">None</Badge>;
  const { variant, label } = map[severity];
  return <Badge variant={variant}>{label}</Badge>;
}
