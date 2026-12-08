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

// ---------------------------------------------------------------------------
// Phase 3: AI chat, approvals, usage
// ---------------------------------------------------------------------------

export type ConversationSummary = {
  id: string;
  title: string;
  mode: OperatingMode;
  pinned: boolean;
  token_count: number;
  cost_usd: number;
  last_message_at: string | null;
  created_at: string;
  updated_at: string;
};

export type ChatCitation = {
  type: string;
  tool?: string;
  args_hash?: string;
};

export type ChatMessageRecord = {
  id: string;
  role: "user" | "assistant" | "system" | "tool";
  content: string;
  citations: ChatCitation[];
  token_in: number;
  token_out: number;
  model_id: string | null;
  created_at: string;
};

export type ProposalRecord = {
  id: string;
  run_id: string | null;
  conversation_id: string | null;
  tool: string;
  args: Record<string, unknown>;
  args_hash: string;
  level: number;
  status: string;
  preview_md: string;
  risk: string;
  expires_at: string;
  approved_at: string | null;
  rejected_at: string | null;
  executed_at: string | null;
  result: Record<string, unknown> | null;
  error_code: string | null;
  created_at: string;
};

export type UsageDay = {
  day: string;
  calls: number;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number;
};

export type UsageResponse = {
  today: UsageDay;
  last_30_days: UsageDay[];
  totals_30_days: {
    calls: number;
    prompt_tokens: number;
    completion_tokens: number;
    cost_usd: number;
  };
  daily_budget_usd: number;
  run_budget_usd: number;
};
