import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { CheckCircle2, Cctv, Plus, Star } from "lucide-react";
import { PageHeader } from "@/components/common/PageHeader";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Switch } from "@/components/ui/switch";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { FormField } from "@/components/common/FormField";
import { EmptyState, LoadingState } from "@/components/common/states";
import { formatDateTime } from "@/lib/utils";
import { cn } from "@/lib/utils";
import { useActiveProject } from "@/features/projects/useActiveProject";
import { useCreateProject, useToggleProjectActive } from "@/features/projects/queries";
import { useOrganizations } from "@/features/organizations/queries";

const projectSchema = z.object({
  organization_id: z.string().min(1, "Select an organization"),
  name: z.string().min(1, "Name is required").max(255),
  slug: z
    .string()
    .max(255)
    .regex(/^[a-z0-9-]*$/, "Lowercase letters, numbers and hyphens only")
    .optional()
    .or(z.literal("")),
  is_active: z.boolean(),
});
type ProjectFormValues = z.infer<typeof projectSchema>;

export function ProjectsPage() {
  const { projects, isLoading, activeProjectId, setActiveProjectId } = useActiveProject();
  const toggle = useToggleProjectActive();
  const [createOpen, setCreateOpen] = useState(false);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Projects"
        description="Workspaces that scope cameras, zones, and processing jobs."
        actions={
          <Button onClick={() => setCreateOpen(true)}>
            <Plus className="h-4 w-4" /> New project
          </Button>
        }
      />

      {isLoading ? (
        <LoadingState />
      ) : projects.length === 0 ? (
        <EmptyState
          icon={Cctv}
          title="No projects"
          description="Create a project (inside an organization) to begin adding cameras."
          action={
            <Button onClick={() => setCreateOpen(true)}>
              <Plus className="h-4 w-4" /> New project
            </Button>
          }
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {projects.map((project) => {
            const isActiveSelection = project.id === activeProjectId;
            return (
              <Card key={project.id} className={cn(isActiveSelection && "border-primary")}>
                <CardHeader className="pb-3">
                  <div className="flex items-center justify-between">
                    <CardTitle className="flex items-center gap-2 text-base">
                      <Cctv className="h-4 w-4 text-primary" />
                      {project.name}
                    </CardTitle>
                    <Badge variant={project.is_active ? "success" : "muted"}>
                      {project.is_active ? "Active" : "Inactive"}
                    </Badge>
                  </div>
                </CardHeader>
                <CardContent className="space-y-3">
                  <p className="text-xs text-muted-foreground">Created {formatDateTime(project.created_at)}</p>
                  <div className="flex items-center justify-between rounded-md border border-border p-2.5">
                    <span className="text-sm">Active</span>
                    <Switch
                      checked={project.is_active}
                      disabled={toggle.isPending}
                      onCheckedChange={(v) => toggle.mutate({ id: project.id, active: v })}
                    />
                  </div>
                  <Button
                    variant={isActiveSelection ? "default" : "outline"}
                    size="sm"
                    className="w-full"
                    onClick={() => setActiveProjectId(project.id)}
                  >
                    {isActiveSelection ? (
                      <>
                        <CheckCircle2 className="h-4 w-4" /> Selected
                      </>
                    ) : (
                      <>
                        <Star className="h-4 w-4" /> Set as active
                      </>
                    )}
                  </Button>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}

      <CreateProjectDialog open={createOpen} onOpenChange={setCreateOpen} />
    </div>
  );
}

function CreateProjectDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const orgs = useOrganizations();
  const create = useCreateProject();
  const form = useForm<ProjectFormValues>({
    resolver: zodResolver(projectSchema),
    defaultValues: { organization_id: "", name: "", slug: "", is_active: true },
  });

  const submit = form.handleSubmit(async (values) => {
    await create.mutateAsync({
      organization_id: values.organization_id,
      name: values.name,
      slug: values.slug || null,
      is_active: values.is_active,
    });
    onOpenChange(false);
    form.reset();
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>New project</DialogTitle>
          <DialogDescription>Projects belong to an organization you can manage.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-4" noValidate>
          <FormField label="Organization" error={form.formState.errors.organization_id?.message}>
            <Select
              value={form.watch("organization_id")}
              onValueChange={(v) => form.setValue("organization_id", v, { shouldValidate: true })}
            >
              <SelectTrigger>
                <SelectValue placeholder={orgs.isLoading ? "Loading…" : "Select organization"} />
              </SelectTrigger>
              <SelectContent>
                {(orgs.data ?? []).map((o) => (
                  <SelectItem key={o.id} value={o.id}>
                    {o.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </FormField>
          <FormField label="Name" htmlFor="proj-name" error={form.formState.errors.name?.message}>
            <Input id="proj-name" {...form.register("name")} placeholder="Downtown Store" />
          </FormField>
          <FormField label="Slug" htmlFor="proj-slug" error={form.formState.errors.slug?.message} hint="Optional.">
            <Input id="proj-slug" {...form.register("slug")} placeholder="downtown-store" />
          </FormField>
          <div className="flex items-center justify-between rounded-md border border-border p-3">
            <span className="text-sm">Active on creation</span>
            <Switch checked={form.watch("is_active")} onCheckedChange={(v) => form.setValue("is_active", v)} />
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={form.formState.isSubmitting || (orgs.data?.length ?? 0) === 0}>
              Create
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export default ProjectsPage;
