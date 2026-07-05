import { useCallback, useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { setSessionExpiredHandler } from "@/lib/api/client";
import { tokenStore } from "@/lib/api/tokenStore";
import type { UserResponse } from "@/types/api";
import { AuthContext, type AuthContextValue } from "./auth-context";
import * as authApi from "./authApi";
import type { LoginInput } from "./authApi";

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUserState] = useState<UserResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const queryClient = useQueryClient();

  const loadUser = useCallback(async () => {
    if (!tokenStore.getAccess() && !tokenStore.getRefresh()) {
      setUserState(null);
      setIsLoading(false);
      return;
    }
    try {
      const me = await authApi.getCurrentUser();
      setUserState(me);
    } catch {
      tokenStore.clear();
      setUserState(null);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadUser();
  }, [loadUser]);

  // When the API client gives up on refreshing, drop the session everywhere.
  useEffect(() => {
    setSessionExpiredHandler(() => {
      setUserState(null);
      queryClient.clear();
    });
    return () => setSessionExpiredHandler(null);
  }, [queryClient]);

  const login = useCallback(async (input: LoginInput) => {
    await authApi.login(input);
    const me = await authApi.getCurrentUser();
    setUserState(me);
  }, []);

  const logout = useCallback(async () => {
    await authApi.logout();
    setUserState(null);
    queryClient.clear();
  }, [queryClient]);

  const refreshUser = useCallback(async () => {
    const me = await authApi.getCurrentUser();
    setUserState(me);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isAuthenticated: !!user,
      isLoading,
      isSuperAdmin: !!user?.is_super_admin,
      login,
      logout,
      refreshUser,
      setUser: setUserState,
    }),
    [user, isLoading, login, logout, refreshUser],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
