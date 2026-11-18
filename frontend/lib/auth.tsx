"use client";

import React, { createContext, useContext, useState, useEffect } from "react";
import { apiFetch, setAccessToken } from "@/lib/api";
import { useRouter } from "next/navigation";

export interface User {
  id: string;
  name: string;
  email: string;
  role: "admin" | "teacher" | "student";
  is_active: boolean;
  created_at: string;
}

interface AuthContextType {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (name: string, email: string, password: string, role?: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const router = useRouter();

  // On mount, check if there's an active session via /auth/refresh or /auth/me
  useEffect(() => {
    async function loadUser() {
      try {
        const refreshData = await apiFetch<{ access_token: string; user: User }>(
          "/auth/refresh",
          { method: "POST", retryOn401: false }
        );
        setAccessToken(refreshData.access_token);
        setUser(refreshData.user);
      } catch {
        setUser(null);
        setAccessToken(null);
      } finally {
        setLoading(false);
      }
    }
    loadUser();
  }, []);

  const login = async (email: string, password: string) => {
    const data = await apiFetch<{ access_token: string; user: User }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
      retryOn401: false,
    });
    setAccessToken(data.access_token);
    setUser(data.user);
    router.push("/courses");
  };

  const register = async (name: string, email: string, password: string, role: string = "student") => {
    await apiFetch<User>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ name, email, password, role }),
      retryOn401: false,
    });
    // Immediately log in upon successful registration
    await login(email, password);
  };

  const logout = async () => {
    try {
      await apiFetch("/auth/logout", { method: "POST", retryOn401: false });
    } finally {
      setAccessToken(null);
      setUser(null);
      router.push("/login");
    }
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}
