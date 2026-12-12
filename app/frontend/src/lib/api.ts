import axios from 'axios';

export const AUTH_STORAGE_KEY = 'wanderlust-auth';

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_PATH || '',
});

api.interceptors.request.use((config) => {
  try {
    const stored = localStorage.getItem(AUTH_STORAGE_KEY);
    if (stored) {
      const { accessToken } = JSON.parse(stored);
      if (accessToken) {
        config.headers.Authorization = `Bearer ${accessToken}`;
      }
    }
  } catch {
    // ignore malformed storage
  }
  return config;
});
