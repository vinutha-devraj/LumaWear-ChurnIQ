import { createContext, useContext, useEffect, useState } from "react";
import { API_BASE_URL } from "../config/env";

const AuthContext = createContext(null);
const TOKEN_KEY = "lumawear-auth-token";

async function readResponse(response) {
  return response.json().catch(() => ({}));
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [token, setToken] = useState(() => localStorage.getItem(TOKEN_KEY));
  const clearAuth = () => {
    localStorage.removeItem(TOKEN_KEY);
    setToken(null);
    setUser(null);
  };
  const completeAuth = ({ accessToken, token: legacyToken, user: account }) => {
    const nextToken = accessToken || legacyToken;
    localStorage.setItem(TOKEN_KEY, nextToken);
    setToken(nextToken);
    setUser(account);
    return account;
  };
  const fetchJson = async (path, options = {}, requestToken = token) => {
    const method = options.method || "GET";
    const targetUrl = `${API_BASE_URL}${path}`;
    try {
      const response = await fetch(targetUrl, {
        ...options,
        credentials: "include",
        headers: { "Content-Type": "application/json", ...(requestToken ? { Authorization: `Bearer ${requestToken}` } : {}), ...options.headers },
      });
      const data = await readResponse(response);
      return { response, data };
    } catch (networkError) {
      console.error(`[API Network/CORS Error] ${method} ${targetUrl} failed:`, networkError?.message || networkError);
      console.error(`[API Diagnostic] Ensure backend is running at ${API_BASE_URL} and allows requests from ${typeof window !== "undefined" ? window.location?.origin : "current origin"}.`);
      throw networkError;
    }
  };
  const refreshSession = async () => {
    const { response, data } = await fetchJson("/auth/refresh", { method: "POST" }, undefined);
    if (!response.ok) throw new Error(data.message || "Your session expired. Please sign in again.");
    return completeAuth(data);
  };
  const request = async (path, options = {}, requestToken = token, allowRefresh = true) => {
    const { response, data } = await fetchJson(path, options, requestToken);
    if (response.ok) return data;
    if (response.status === 401 && allowRefresh && path !== "/auth/refresh" && path !== "/auth/login" && path !== "/auth/register") {
      try {
        const nextToken = await refreshSession();
        const retried = await fetchJson(path, options, localStorage.getItem(TOKEN_KEY) || nextToken);
        if (retried.response.ok) return retried.data;
        throw new Error(retried.data?.message || retried.data?.error || `HTTP ${retried.response.status}: Failed to process request.`);
      } catch (error) {
        clearAuth();
        throw new Error(error.message || "Your session expired. Please sign in again.");
      }
    }
    throw new Error(data?.message || data?.error || `HTTP ${response.status}: Failed to process request.`);
  };
  useEffect(() => {
    let active = true;
    if (!token) {
      setLoading(false);
      return () => {
        active = false;
      };
    }
    request("/auth/me", {}, token)
      .then(({ user: account }) => {
        if (active) setUser(account);
      })
      .catch(() => {
        if (active) clearAuth();
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [token]);

  const signIn = async (credentials) => completeAuth(await request("/auth/login", { method: "POST", body: JSON.stringify(credentials) }, undefined, false));
  const signUp = async (details) => completeAuth(await request("/auth/register", { method: "POST", body: JSON.stringify(details) }, undefined, false));
  const signOut = async () => {
    try {
      await request("/auth/logout", { method: "POST" }, token, false);
    } catch {
      // Clear local state even if the server session is already gone.
    }
    clearAuth();
  };
  const forgotPassword = async (email) => {
    return await request("/auth/forgot-password", {
      method: "POST",
      body: JSON.stringify({ email }),
    }, undefined, false);
  };
  const resetPassword = async ({ token, password }) => {
    return await request("/auth/reset-password", {
      method: "POST",
      body: JSON.stringify({ token, password }),
    }, undefined, false);
  };
  const verifyResetToken = async (resetToken) => {
    return await request(`/auth/reset-password/verify?token=${encodeURIComponent(resetToken)}`, {}, undefined, false);
  };
  const api = (path, options) => request(path, options, token);
  const logActivity = async (activity) => {
    if (!token || !user) return null;
    try {
      return await request("/activity", { method: "POST", body: JSON.stringify(activity) }, token, true);
    } catch {
      return null;
    }
  };

  const value = {
    user,
    token,
    loading,
    signIn,
    signUp,
    signOut,
    forgotPassword,
    resetPassword,
    verifyResetToken,
    api,
    logActivity,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
export function useAuth() { const context = useContext(AuthContext); if (!context) throw new Error("useAuth must be used within AuthProvider"); return context; }
