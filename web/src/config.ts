/**
 * Application configuration derived from environment variables.
 * All VITE_* variables are injected at build time by Vite.
 */
export const config = {
  apiBaseUrl: import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000',
  appName: import.meta.env.VITE_APP_NAME || 'MeetMind AI',
  appVersion: import.meta.env.VITE_APP_VERSION || '0.1.0',
  environment: import.meta.env.VITE_ENVIRONMENT || 'development',
  isDevelopment: import.meta.env.DEV,
  isProduction: import.meta.env.PROD,
} as const
