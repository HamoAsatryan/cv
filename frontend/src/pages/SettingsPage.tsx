import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2, LogOut, Monitor, Moon, Sun } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { PageHeader } from "@/components/common/PageHeader";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import { FormField } from "@/components/common/FormField";
import { toast } from "@/components/ui/sonner";
import { toErrorMessage } from "@/lib/api/errors";
import { API } from "@/lib/config";
import { cn } from "@/lib/utils";
import { useTheme } from "@/components/theme/useTheme";
import type { Theme } from "@/components/theme/theme-context";
import { useAuth } from "@/features/auth/useAuth";
import { changePassword, updateProfile } from "@/features/auth/authApi";
import {
  passwordSchema,
  profileSchema,
  type PasswordFormValues,
  type ProfileFormValues,
} from "@/features/auth/schemas";

export function SettingsPage() {
  const { user, setUser, logout } = useAuth();
  const navigate = useNavigate();
  const { theme, setTheme } = useTheme();

  const profileForm = useForm<ProfileFormValues>({
    resolver: zodResolver(profileSchema),
    values: { full_name: user?.full_name ?? "" },
  });

  const passwordForm = useForm<PasswordFormValues>({
    resolver: zodResolver(passwordSchema),
    defaultValues: { current_password: "", new_password: "", confirm: "" },
  });

  const onSaveProfile = profileForm.handleSubmit(async (values) => {
    try {
      const updated = await updateProfile(values.full_name);
      setUser(updated);
      toast.success("Profile updated");
    } catch (err) {
      toast.error("Could not update profile", { description: toErrorMessage(err) });
    }
  });

  const onChangePassword = passwordForm.handleSubmit(async (values) => {
    try {
      await changePassword(values.current_password, values.new_password);
      toast.success("Password changed");
      passwordForm.reset();
    } catch (err) {
      toast.error("Could not change password", { description: toErrorMessage(err) });
    }
  });

  const themeOptions: { value: Theme; label: string; icon: typeof Sun }[] = [
    { value: "light", label: "Light", icon: Sun },
    { value: "dark", label: "Dark", icon: Moon },
    { value: "system", label: "System", icon: Monitor },
  ];

  return (
    <div className="space-y-6">
      <PageHeader title="Settings" description="Manage your profile, security, and appearance." />

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Profile</CardTitle>
            <CardDescription>Update your account details.</CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={onSaveProfile} className="space-y-4" noValidate>
              <FormField label="Email">
                <Input value={user?.email ?? ""} disabled />
              </FormField>
              <FormField label="Full name" htmlFor="full-name" error={profileForm.formState.errors.full_name?.message}>
                <Input id="full-name" {...profileForm.register("full_name")} />
              </FormField>
              <div className="flex items-center gap-2">
                {user?.is_super_admin && <Badge>Super Admin</Badge>}
                <Badge variant="muted">{user?.status}</Badge>
              </div>
              <Button type="submit" disabled={profileForm.formState.isSubmitting}>
                {profileForm.formState.isSubmitting && <Loader2 className="h-4 w-4 animate-spin" />}
                Save profile
              </Button>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Password</CardTitle>
            <CardDescription>Change your account password.</CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={onChangePassword} className="space-y-4" noValidate>
              <FormField
                label="Current password"
                htmlFor="cur-pass"
                error={passwordForm.formState.errors.current_password?.message}
              >
                <Input id="cur-pass" type="password" autoComplete="current-password" {...passwordForm.register("current_password")} />
              </FormField>
              <FormField
                label="New password"
                htmlFor="new-pass"
                error={passwordForm.formState.errors.new_password?.message}
                hint="At least 8 characters."
              >
                <Input id="new-pass" type="password" autoComplete="new-password" {...passwordForm.register("new_password")} />
              </FormField>
              <FormField label="Confirm" htmlFor="conf-pass" error={passwordForm.formState.errors.confirm?.message}>
                <Input id="conf-pass" type="password" autoComplete="new-password" {...passwordForm.register("confirm")} />
              </FormField>
              <Button type="submit" disabled={passwordForm.formState.isSubmitting}>
                {passwordForm.formState.isSubmitting && <Loader2 className="h-4 w-4 animate-spin" />}
                Change password
              </Button>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Appearance</CardTitle>
            <CardDescription>Choose your preferred theme.</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="grid grid-cols-3 gap-2">
              {themeOptions.map(({ value, label, icon: Icon }) => (
                <button
                  key={value}
                  onClick={() => setTheme(value)}
                  className={cn(
                    "flex flex-col items-center gap-2 rounded-lg border p-4 transition-colors",
                    theme === value ? "border-primary bg-primary/5" : "border-border hover:bg-accent",
                  )}
                >
                  <Icon className="h-5 w-5" />
                  <span className="text-sm">{label}</span>
                </button>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Connected services</CardTitle>
            <CardDescription>Backend endpoints this console consumes.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            {(Object.entries(API) as [string, string][]).map(([name, url]) => (
              <div key={name} className="flex items-center justify-between gap-4">
                <span className="capitalize text-muted-foreground">{name}</span>
                <span className="truncate font-mono text-xs">{url}</span>
              </div>
            ))}
            <Separator className="my-3" />
            <Button
              variant="destructive"
              onClick={async () => {
                await logout();
                navigate("/login");
              }}
            >
              <LogOut className="h-4 w-4" /> Sign out
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export default SettingsPage;
