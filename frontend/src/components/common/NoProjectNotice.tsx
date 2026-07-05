import { Link } from "react-router-dom";
import { FolderKanban } from "lucide-react";
import { Button } from "@/components/ui/button";
import { EmptyState } from "./states";

export function NoProjectNotice() {
  return (
    <EmptyState
      icon={FolderKanban}
      title="No active project"
      description="This view is scoped to a project. Create or select one to continue."
      action={
        <Button asChild variant="outline">
          <Link to="/projects">Go to projects</Link>
        </Button>
      }
    />
  );
}
