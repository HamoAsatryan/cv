import { Toaster as SonnerToaster } from "sonner";
import { useTheme } from "@/components/theme/useTheme";

export function Toaster() {
  const { resolvedTheme } = useTheme();
  return (
    <SonnerToaster
      theme={resolvedTheme}
      position="bottom-right"
      toastOptions={{
        classNames: {
          toast: "group border-border bg-card text-card-foreground",
        },
      }}
    />
  );
}

export { toast } from "sonner";
