import {
  Activity,
  Building2,
  Camera,
  Cctv,
  Cpu,
  Film,
  HeartPulse,
  LayoutDashboard,
  Lightbulb,
  Map,
  Power,
  Settings,
  ShieldCheck,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  label: string;
  to: string;
  icon: LucideIcon;
  /** Only visible to super admins when true. */
  superAdminOnly?: boolean;
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

export const NAV_GROUPS: NavGroup[] = [
  {
    label: "Overview",
    items: [
      { label: "Dashboard", to: "/", icon: LayoutDashboard },
      { label: "Analytics", to: "/analytics", icon: Activity },
      { label: "Recommendations", to: "/recommendations", icon: Lightbulb },
      { label: "Business Rules", to: "/business-rules", icon: ShieldCheck },
    ],
  },
  {
    label: "Fleet",
    items: [
      { label: "Cameras", to: "/cameras", icon: Camera },
      { label: "Zones", to: "/zones", icon: Map },
      { label: "Processing", to: "/processing", icon: Cpu },
      { label: "Video Analysis", to: "/videos", icon: Film },
    ],
  },
  {
    label: "Administration",
    items: [
      { label: "Organizations", to: "/organizations", icon: Building2 },
      { label: "Projects", to: "/projects", icon: Cctv },
      { label: "Runtime", to: "/runtime", icon: Power },
      { label: "System Health", to: "/health", icon: HeartPulse },
      { label: "Settings", to: "/settings", icon: Settings },
    ],
  },
];
