import axios from "axios";
import { supabase } from "../config/supabase.js";

const instance = axios.create({
  baseURL: import.meta.env.VITE_API_BASE || "http://localhost:8000/api",
  timeout: 10000,
});

// Read the token from the Supabase session instead of a copy in localStorage.
// The Supabase client refreshes the token automatically before it expires,
// so API calls keep working after the first hour.
instance.interceptors.request.use(async (config) => {
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token ?? localStorage.getItem("token");
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

export default instance;
