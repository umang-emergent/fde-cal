import axios from "axios";
import { useCallback } from "react";
import { useAuth } from "@clerk/react";
import { useQuery } from "@tanstack/react-query";

export const API = `${process.env.REACT_APP_BACKEND_URL}/api`;

export const publicApi = async (method, url, data) => (await axios({ method, url: API + url, data })).data;

export function useApi() {
  const { getToken } = useAuth();
  return useCallback(
    async (method, url, data) => {
      const token = await getToken();
      const res = await axios({ method, url: API + url, data, headers: { Authorization: `Bearer ${token}` } });
      return res.data;
    },
    [getToken]
  );
}

export function useMe() {
  const api = useApi();
  return useQuery({ queryKey: ["me"], queryFn: () => api("get", "/me") });
}

export function errMsg(e, fallback = "Something went wrong") {
  const d = e?.response?.data?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d.length) return d[0].msg?.replace("Value error, ", "") || fallback;
  return fallback;
}

export const publicUrl = (path) => `${window.location.origin}${path}`;
