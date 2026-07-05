import { FolderKanban } from "lucide-react";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useActiveProject } from "@/features/projects/useActiveProject";

export function ProjectSwitcher() {
  const { projects, activeProjectId, setActiveProjectId, isLoading } = useActiveProject();

  if (isLoading) {
    return <div className="h-9 w-48 animate-pulse rounded-md bg-muted" />;
  }

  if (projects.length === 0) {
    return (
      <div className="flex items-center gap-2 rounded-md border border-dashed border-border px-3 py-1.5 text-xs text-muted-foreground">
        <FolderKanban className="h-4 w-4" />
        No projects
      </div>
    );
  }

  return (
    <Select value={activeProjectId ?? undefined} onValueChange={setActiveProjectId}>
      <SelectTrigger className="w-52" aria-label="Active project">
        <div className="flex items-center gap-2 truncate">
          <FolderKanban className="h-4 w-4 shrink-0 text-muted-foreground" />
          <SelectValue placeholder="Select project" />
        </div>
      </SelectTrigger>
      <SelectContent>
        {projects.map((project) => (
          <SelectItem key={project.id} value={project.id}>
            {project.name}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
