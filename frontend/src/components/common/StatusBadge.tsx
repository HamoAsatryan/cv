import { Badge, type BadgeProps } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

type Tone = "success" | "warning" | "destructive" | "muted" | "default";

const toneToVariant: Record<Tone, BadgeProps["variant"]> = {
  success: "success",
  warning: "warning",
  destructive: "destructive",
  muted: "muted",
  default: "default",
};

const dotColor: Record<Tone, string> = {
  success: "bg-success",
  warning: "bg-[color:var(--warning)]",
  destructive: "bg-destructive",
  muted: "bg-muted-foreground",
  default: "bg-primary",
};

export function StatusBadge({ tone, label, dot = true }: { tone: Tone; label: string; dot?: boolean }) {
  return (
    <Badge variant={toneToVariant[tone]} className="gap-1.5">
      {dot && <span className={cn("h-1.5 w-1.5 rounded-full", dotColor[tone])} aria-hidden />}
      {label}
    </Badge>
  );
}

/** Map arbitrary status-like strings to a badge tone. */
export function toneForStatus(status: string): Tone {
  switch (status) {
    case "healthy":
    case "running":
    case "active":
    case "operational":
    case "completed":
      return "success";
    case "degraded":
    case "paused":
    case "pending":
    case "stopped":
      return "warning";
    case "error":
    case "unhealthy":
    case "unavailable":
    case "disabled":
      return status === "disabled" ? "muted" : "destructive";
    default:
      return "muted";
  }
}
