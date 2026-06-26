"use client";

import { createContext, useContext, useEffect, useState, ReactNode } from "react";
import { jwtDecode } from "jwt-decode";
import api from "./api";

interface Agent {
  sub: string;
  email: string;
  role: string;
  store_id: number;
  store_name?: string;
  store_code?: string;
  first_name: string;
  last_name: string;
}

interface AuthContextType {
  agent: Agent | null;
  token: string | null;
  login: (googleIdToken: string) => Promise<void>;
  logout: () => void;
  switchStore: (storeId: number) => Promise<void>;
  isLoading: boolean;
}

const AuthContext = createContext<AuthContextType | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [agent, setAgent] = useState<Agent | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    const stored = localStorage.getItem("bdc_token");
    if (stored) {
      try {
        const decoded = jwtDecode<Agent>(stored);
        const exp = (decoded as any).exp * 1000;
        if (exp > Date.now()) {
          setToken(stored);
          setAgent(decoded);
        } else {
          localStorage.removeItem("bdc_token");
        }
      } catch {
        localStorage.removeItem("bdc_token");
      }
    }
    setIsLoading(false);
  }, []);

  const login = async (googleIdToken: string) => {
    const res = await api.post("/auth/google", { id_token: googleIdToken });
    const { access_token, agent: agentInfo } = res.data;
    localStorage.setItem("bdc_token", access_token);
    setToken(access_token);
    setAgent(jwtDecode<Agent>(access_token));
  };

  const logout = () => {
    localStorage.removeItem("bdc_token");
    setToken(null);
    setAgent(null);
  };

  const switchStore = async (storeId: number) => {
    const res = await api.post("/auth/switch-store", { store_id: storeId });
    const newToken = res.data.access_token;
    localStorage.setItem("bdc_token", newToken);
    setToken(newToken);
    setAgent(jwtDecode<Agent>(newToken));
  };

  return (
    <AuthContext.Provider value={{ agent, token, login, logout, switchStore, isLoading }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}

export function useRequireAuth(allowedRoles?: string[]) {
  const { agent, isLoading } = useAuth();
  return { agent, isLoading, authorized: !allowedRoles || (!!agent && allowedRoles.includes(agent.role)) };
}
