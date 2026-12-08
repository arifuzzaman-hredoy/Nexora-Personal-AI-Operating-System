export type User = {
  id: string;
  email: string;
  display_name: string;
  role: string;
  totp_enabled: boolean;
  created_at: string;
};

export type OperatingMode = "manual" | "assisted" | "autonomous";

export type SessionResponse = {
  user: User;
  csrf_token: string;
  mode: OperatingMode;
  autonomy_paused: boolean;
  session_expires_at: string;
};

export type LoginResponse = {
  user: User;
  csrf_token: string;
  expires_at: string;
  mode: OperatingMode;
  autonomy_paused: boolean;
};

export type SessionInfo = {
  id: string;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  user_agent: string | null;
  current: boolean;
};

export type SetupStatus = {
  setup_completed: boolean;
};

export type HealthResponse = {
  status: "ok" | "degraded";
  version: string;
  environment: string;
  uptime_seconds: number;
  dependencies: Record<string, { status: string; detail: string | null }>;
};

export type InfoResponse = {
  app_name: string;
  version: string;
  environment: string;
  deployment_scope: string;
  features: Record<string, boolean>;
};

export type SettingsResponse = {
  timezone: string;
  locale: string;
  theme: "system" | "light" | "dark";
  currency: string;
  units: string;
  week_start: number;
  daily_brief_time: string | null;
  operating_mode: OperatingMode;
  autonomy_paused: boolean;
  updated_at: string;
};

export type TotpSetup = {
  secret: string;
  otpauth_url: string;
};

export type ErrorEnvelope = {
  error: {
    code: string;
    message: string;
    request_id: string | null;
    details: Record<string, unknown>;
  };
};
