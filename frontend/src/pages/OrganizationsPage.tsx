import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Building2, Plus, Users } from "lucide-react";
import { PageHeader } from "@/components/common/PageHeader";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { FormField } from "@/components/common/FormField";
import { EmptyState, ErrorState, LoadingState } from "@/components/common/states";
import { roleLabels } from "@/lib/labels";
import { formatDateTime } from "@/lib/utils";
import { useCreateOrganization, useOrganizationMembers, useOrganizations } from "@/features/organizations/queries";

const orgSchema = z.object({
  name: z.string().min(1, "Name is required").max(255),
  slug: z
    .string()
    .max(255)
    .regex(/^[a-z0-9-]*$/, "Lowercase letters, numbers and hyphens only")
    .optional()
    .or(z.literal("")),
});
type OrgFormValues = z.infer<typeof orgSchema>;

export function OrganizationsPage() {
  const orgs = useOrganizations();
  const [createOpen, setCreateOpen] = useState(false);
  const [membersFor, setMembersFor] = useState<string | null>(null);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Organizations"
        description="Tenants that own projects, cameras, and zones."
        actions={
          <Button onClick={() => setCreateOpen(true)}>
            <Plus className="h-4 w-4" /> New organization
          </Button>
        }
      />

      {orgs.isLoading ? (
        <LoadingState />
      ) : orgs.isError ? (
        <ErrorState error={orgs.error} onRetry={() => orgs.refetch()} />
      ) : (orgs.data?.length ?? 0) === 0 ? (
        <EmptyState
          icon={Building2}
          title="No organizations"
          description="Create your first organization to get started."
          action={
            <Button onClick={() => setCreateOpen(true)}>
              <Plus className="h-4 w-4" /> New organization
            </Button>
          }
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {orgs.data!.map((org) => (
            <Card key={org.id}>
              <CardHeader className="pb-3">
                <div className="flex items-center justify-between">
                  <CardTitle className="flex items-center gap-2 text-base">
                    <Building2 className="h-4 w-4 text-primary" />
                    {org.name}
                  </CardTitle>
                  <Badge variant="muted">{org.slug}</Badge>
                </div>
              </CardHeader>
              <CardContent className="space-y-3">
                <p className="text-xs text-muted-foreground">Created {formatDateTime(org.created_at)}</p>
                <Button variant="outline" size="sm" className="w-full" onClick={() => setMembersFor(org.id)}>
                  <Users className="h-4 w-4" /> View members
                </Button>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      <CreateOrgDialog open={createOpen} onOpenChange={setCreateOpen} />
      <MembersDialog orgId={membersFor} onClose={() => setMembersFor(null)} />
    </div>
  );
}

function CreateOrgDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const create = useCreateOrganization();
  const form = useForm<OrgFormValues>({ resolver: zodResolver(orgSchema), defaultValues: { name: "", slug: "" } });

  const submit = form.handleSubmit(async (values) => {
    await create.mutateAsync({ name: values.name, slug: values.slug || null });
    onOpenChange(false);
    form.reset();
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>New organization</DialogTitle>
          <DialogDescription>You become the owner and an org admin.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-4" noValidate>
          <FormField label="Name" htmlFor="org-name" error={form.formState.errors.name?.message}>
            <Input id="org-name" {...form.register("name")} placeholder="Acme Retail" />
          </FormField>
          <FormField
            label="Slug"
            htmlFor="org-slug"
            error={form.formState.errors.slug?.message}
            hint="Optional. Derived from the name when left blank."
          >
            <Input id="org-slug" {...form.register("slug")} placeholder="acme-retail" />
          </FormField>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={form.formState.isSubmitting}>
              Create
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function MembersDialog({ orgId, onClose }: { orgId: string | null; onClose: () => void }) {
  const members = useOrganizationMembers(orgId);
  return (
    <Dialog open={!!orgId} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Members</DialogTitle>
          <DialogDescription>People with access to this organization.</DialogDescription>
        </DialogHeader>
        {members.isLoading ? (
          <LoadingState className="py-6" />
        ) : members.isError ? (
          <ErrorState error={members.error} onRetry={() => members.refetch()} />
        ) : (members.data?.length ?? 0) === 0 ? (
          <p className="py-6 text-center text-sm text-muted-foreground">No members.</p>
        ) : (
          <div className="space-y-2">
            {members.data!.map((m) => (
              <div key={m.user_id} className="flex items-center justify-between rounded-md border border-border p-3">
                <span className="truncate font-mono text-xs">{m.user_id}</span>
                <Badge variant="secondary">{roleLabels[m.role]}</Badge>
              </div>
            ))}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

export default OrganizationsPage;
