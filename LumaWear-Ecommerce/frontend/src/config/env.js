export const APP_NAME = import.meta.env?.VITE_APP_NAME || "LumaWear";

function resolveApiBaseUrl() {
  if (import.meta.env?.VITE_API_BASE_URL) {
    return import.meta.env.VITE_API_BASE_URL;
  }
  if (typeof window !== "undefined" && window.location) {
    const hostname = window.location.hostname;
    if (hostname && hostname !== "localhost" && hostname !== "127.0.0.1") {
      return `${window.location.protocol}//${hostname}:4000/api`;
    }
  }
  return "http://localhost:4000/api";
}

export const API_BASE_URL = resolveApiBaseUrl();

