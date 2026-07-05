import { useState } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2, ScanEye } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { FormField } from "@/components/common/FormField";
import { ThemeToggle } from "@/components/theme/ThemeToggle";
import { toast } from "@/components/ui/sonner";
import { toErrorMessage } from "@/lib/api/errors";
import { useAuth } from "@/features/auth/useAuth";
import { register as registerUser } from "@/features/auth/authApi";
import {
  loginSchema,
  registerSchema,
  type LoginFormValues,
  type RegisterFormValues,
} from "@/features/auth/schemas";

export function LoginPage() {
  const { isAuthenticated, isLoading, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [serverError, setServerError] = useState<string | null>(null);
  const from = (location.state as { from?: string } | null)?.from ?? "/";

  const loginForm = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: "", password: "" },
  });

  const registerForm = useForm<RegisterFormValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: { full_name: "", email: "", password: "", confirm: "" },
  });

  if (!isLoading && isAuthenticated) {
    return <Navigate to={from} replace />;
  }

  const onLogin = loginForm.handleSubmit(async (values) => {
    setServerError(null);
    try {
      await login(values);
      navigate(from, { replace: true });
    } catch (err) {
      setServerError(toErrorMessage(err));
    }
  });

  const onRegister = registerForm.handleSubmit(async (values) => {
    setServerError(null);
    try {
      await registerUser({ full_name: values.full_name, email: values.email, password: values.password });
      toast.success("Account created", { description: "You can now sign in." });
      await login({ email: values.email, password: values.password });
      navigate(from, { replace: true });
    } catch (err) {
      setServerError(toErrorMessage(err));
    }
  });

  return (
    <div className="relative flex min-h-screen items-center justify-center bg-gradient-to-br from-background via-background to-primary/5 p-4">
      <div className="absolute right-4 top-4">
        <ThemeToggle />
      </div>
      <div className="w-full max-w-md">
        <div className="mb-6 flex flex-col items-center text-center">
          <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-xl bg-primary text-primary-foreground">
            <ScanEye className="h-6 w-6" />
          </div>
          <h1 className="text-xl font-semibold">Retail Intelligence Platform</h1>
          <p className="text-sm text-muted-foreground">Sign in to your console</p>
        </div>

        <Card>
          <Tabs defaultValue="login" onValueChange={() => setServerError(null)}>
            <CardHeader className="pb-2">
              <TabsList className="grid w-full grid-cols-2">
                <TabsTrigger value="login">Sign in</TabsTrigger>
                <TabsTrigger value="register">Create account</TabsTrigger>
              </TabsList>
            </CardHeader>

            {serverError && (
              <div className="px-6 pb-2">
                <Alert variant="destructive">
                  <AlertDescription>{serverError}</AlertDescription>
                </Alert>
              </div>
            )}

            <TabsContent value="login" className="mt-0">
              <form onSubmit={onLogin} noValidate>
                <CardContent className="space-y-4">
                  <FormField label="Email" htmlFor="login-email" error={loginForm.formState.errors.email?.message}>
                    <Input
                      id="login-email"
                      type="email"
                      autoComplete="email"
                      placeholder="you@company.com"
                      {...loginForm.register("email")}
                    />
                  </FormField>
                  <FormField
                    label="Password"
                    htmlFor="login-password"
                    error={loginForm.formState.errors.password?.message}
                  >
                    <Input
                      id="login-password"
                      type="password"
                      autoComplete="current-password"
                      placeholder="••••••••"
                      {...loginForm.register("password")}
                    />
                  </FormField>
                  <Button type="submit" className="w-full" disabled={loginForm.formState.isSubmitting}>
                    {loginForm.formState.isSubmitting && <Loader2 className="h-4 w-4 animate-spin" />}
                    Sign in
                  </Button>
                </CardContent>
              </form>
            </TabsContent>

            <TabsContent value="register" className="mt-0">
              <form onSubmit={onRegister} noValidate>
                <CardContent className="space-y-4">
                  <FormField label="Full name" htmlFor="reg-name" error={registerForm.formState.errors.full_name?.message}>
                    <Input id="reg-name" autoComplete="name" placeholder="Jane Doe" {...registerForm.register("full_name")} />
                  </FormField>
                  <FormField label="Email" htmlFor="reg-email" error={registerForm.formState.errors.email?.message}>
                    <Input
                      id="reg-email"
                      type="email"
                      autoComplete="email"
                      placeholder="you@company.com"
                      {...registerForm.register("email")}
                    />
                  </FormField>
                  <FormField
                    label="Password"
                    htmlFor="reg-password"
                    error={registerForm.formState.errors.password?.message}
                    hint="At least 8 characters."
                  >
                    <Input id="reg-password" type="password" autoComplete="new-password" {...registerForm.register("password")} />
                  </FormField>
                  <FormField label="Confirm password" htmlFor="reg-confirm" error={registerForm.formState.errors.confirm?.message}>
                    <Input id="reg-confirm" type="password" autoComplete="new-password" {...registerForm.register("confirm")} />
                  </FormField>
                  <Button type="submit" className="w-full" disabled={registerForm.formState.isSubmitting}>
                    {registerForm.formState.isSubmitting && <Loader2 className="h-4 w-4 animate-spin" />}
                    Create account
                  </Button>
                </CardContent>
              </form>
            </TabsContent>
          </Tabs>
        </Card>

        <p className="mt-6 text-center text-xs text-muted-foreground">
          Consuming the platform&apos;s existing REST APIs. Configure service URLs via environment variables.
        </p>
      </div>
    </div>
  );
}

export default LoginPage;
