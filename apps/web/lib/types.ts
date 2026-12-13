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

export type AIProviderRecord = {
  name: string;
  configured: boolean;
  is_enabled: boolean;
  base_url: string | null;
  health_status: string;
  last_checked_at: string | null;
  key_hint: string | null;
  model_count: number;
  billing_class?: string;
  hosting?: string;
  data_policy_note?: string | null;
  free_tier_note?: string | null;
};

// ---- Phase 6 platform types ----
export type ModelRecord = {
  id: string;
  provider_name: string;
  model_id: string;
  display_name: string;
  context_window: number;
  max_output: number;
  supports_tools: boolean;
  supports_vision: boolean;
  supports_json: boolean;
  supports_coding: boolean;
  supports_reasoning: boolean;
  supports_audio: boolean;
  supports_embedding: boolean;
  input_cost_per_mtok: number | null;
  output_cost_per_mtok: number | null;
  tier: string;
  is_default: boolean;
  is_enabled: boolean;
  billing: string;
  hosting: string;
  rate_limits: Record<string, unknown>;
  quota_note: string | null;
  last_verified_at: string | null;
  avg_latency_ms: number | null;
  is_verified_free: boolean;
};

export type AgentAssignmentRecord = {
  id: string;
  role: string;
  provider_name: string | null;
  model_id: string | null;
  fallback_chain: string[];
  is_enabled: boolean;
};

export type BenchmarkRecord = {
  id: string;
  provider_name: string;
  model_id: string;
  suite: string;
  score: number | null;
  passed: boolean;
  latency_ms: number | null;
  detail: Record<string, unknown>;
  created_at: string;
};

export type FreePolicyRecord = {
  free_only: boolean;
  paid_providers_enabled: boolean;
  paid_fallback_enabled: boolean;
  max_paid_spend_usd: number;
  paid_spend_allowed: boolean;
  routable_models: string[];
  blocked_models: string[];
  note: string;
};

export type DeviceRecord = {
  id: string;
  name: string;
  kind: string;
  platform: string | null;
  last_seen_at: string | null;
  revoked: boolean;
  created_at: string | null;
};

export type SyncStatusRecord = {
  architecture: string;
  active_devices: number;
  revoked_devices: number;
  conversations: number;
  active_memories: number;
  unread_notifications: number;
  database_primary: string;
  neon_configured: boolean;
  note: string;
};

export type NotificationPreferencesRecord = {
  channels: Record<string, boolean>;
  quiet_start: string | null;
  quiet_end: string | null;
  dedup_window_minutes: number;
  enabled: boolean;
};

export type NotificationDeliveryRecord = {
  id: string;
  notification_id: string;
  channel: string;
  status: string;
  attempts: number;
  error: string | null;
  created_at: string;
};

export type ReadinessRecord = {
  ready: boolean;
  version: string;
  environment: string;
  uptime_seconds: number;
  database_primary: string;
  neon_configured: boolean;
  free_only: boolean;
  migration_version: string | null;
  expected_head: string | null;
  dependencies: Record<string, { status: string; detail: string | null }>;
};

export type VoiceStatusRecord = {
  browser_web_speech: boolean;
  local_whisper_installed: boolean;
  groq_configured: boolean;
  fake_allowed: boolean;
  mode: string;
  live_verified: boolean;
  note: string;
};

export type EmbeddingModelOption = {
  provider: "fake" | "openai";
  model: string;
  dimension: number;
  requires_key: boolean;
};

export type EmbeddingConfigRecord = {
  provider: "fake" | "openai";
  model: string;
  dimension: number;
  openai_configured: boolean;
  available_models: EmbeddingModelOption[];
  indexed_counts: Record<string, number>;
};

export type EmbeddingReembedResult = {
  provider: string;
  model: string;
  dimension: number;
  memories_updated: number;
  chunks_updated: number;
};

// ---------------------------------------------------------------------------
// Memory & Knowledge Intelligence
// ---------------------------------------------------------------------------

export type MemoryStats = {
  total: number;
  confirmed: number;
  unverified: number;
  disputed: number;
  archived: number;
  documents: number;
  open_conflicts: number;
};

export type MemoryItemRecord = {
  id: string;
  user_id: string;
  category: string;
  kind: string;
  content: string;
  source_type: string;
  source_id: string | null;
  source_ref: string | null;
  source_at: string | null;
  confidence: number | null;
  verification_status: string;
  sensitivity: string;
  version: number;
  status: string;
  expires_at: string | null;
  retention: string;
  archived_at: string | null;
  deleted_at: string | null;
  superseded_by: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type MemoryVersionRecord = {
  memory_id: string;
  version: number;
  category: string;
  kind: string;
  content: string;
  confidence: number | null;
  verification_status: string;
  sensitivity: string;
  metadata: Record<string, unknown>;
  reason: string | null;
  actor_type: string | null;
  actor_id: string | null;
  created_at: string;
};

export type MemoryLinkRecord = {
  id: string;
  memory_id: string;
  target_memory_id: string;
  relation: string;
  user_id: string;
  created_at: string;
};

export type MemoryGraphNode = {
  id: string;
  category: string;
  kind: string;
  label: string;
  verification_status: string;
};

export type MemoryGraphEdge = {
  source: string;
  target: string;
  relation: string;
};

export type MemoryGraphRecord = {
  nodes: MemoryGraphNode[];
  edges: MemoryGraphEdge[];
  truncated: boolean;
};

export type MemoryOnboardingResult = {
  created: MemoryItemRecord[];
  skipped_duplicates: string[];
  created_count: number;
};

export type MemoryConflictRecord = {
  id: string;
  user_id: string;
  memory_a_id: string;
  memory_b_id: string;
  status: string;
  resolution: string | null;
  resolved_by: string | null;
  resolved_at: string | null;
  note: string | null;
  created_at: string;
  updated_at: string;
};

export type MemorySearchResultRecord = {
  memory_id: string;
  content: string;
  score: number;
  matched_by: string;
  vector_sim: number;
  keyword_rank: number;
  category: string;
  kind: string;
  source_type: string;
  verification_status: string;
  confidence: number | null;
  sensitivity: string;
};

export type DocumentRecord = {
  id: string;
  user_id: string;
  filename: string;
  media_type: string;
  sha256: string;
  size_bytes: number;
  status: string;
  error: string | null;
  chunk_count: number;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type MemoryDocumentChunkRecord = {
  id: string;
  document_id: string;
  user_id: string;
  seq: number;
  content: string;
  content_redacted: string;
  location: string | null;
  embedding_model: string | null;
  embedding_dim: number | null;
  created_at: string;
};

export type MemoryFilters = {
  category?: string;
  kind?: string;
  source_type?: string;
  verification_status?: string;
  sensitivity?: string;
  status?: string;
  confidence_min?: number;
  confidence_max?: number;
  include_sensitive?: boolean;
  cursor?: string;
  limit?: number;
};

// ---------------------------------------------------------------------------
// Step 4: vision (camera / screen share), SOUL preset, daily briefing
// ---------------------------------------------------------------------------

export type VisionSource = "camera" | "screen";
export type VisionLanguage = "auto" | "bn-BD" | "en-US";
export type VisionMode = "live" | "fake" | "mock";

export type VisionAnalyzeResult = {
  analysis: string;
  source: VisionSource;
  language: VisionLanguage;
  provider: string;
  model_id: string;
  mode: VisionMode;
  media_type: string;
  image_bytes: number;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number;
};

export type SoulPersonality = "friendly" | "focused" | "creative" | "calm" | "professional";
export type SoulTone = "warm" | "formal" | "casual" | "direct" | "playful";

export type SoulPreset = {
  personality: SoulPersonality;
  tone: SoulTone;
  language: VisionLanguage;
  is_custom: boolean;
  updated_at: string | null;
};

export type Headline = {
  title: string;
  url: string;
  source: string;
  published_at: string | null;
};

export type HeadlinesResponse = {
  items: Headline[];
  generated_at: string;
  cached: boolean;
};

export type TodayTask = {
  id: string;
  title: string;
  priority: string;
  status: string;
  deadline: string | null;
  overdue: boolean;
};

// ---------------------------------------------------------------------------
// Step 5: Proactive Care suggestions + Telegram delivery preferences
// ---------------------------------------------------------------------------

export type ProactivePriority = "low" | "normal" | "high" | "urgent";

export type ProactiveSuggestion = {
  id: string;
  kind: string;
  title: string;
  description: string;
  priority: ProactivePriority;
  domain: string;
  source_ref: string | null;
  suggested_action: Record<string, unknown>;
  status: string;
  created_at: string;
  separated_from_executed_actions: boolean;
};

export type ProactiveDeliveryPreferences = {
  enabled: boolean;
  quiet_start: string | null;
  quiet_end: string | null;
  telegram_delivery_config_enabled: boolean;
  telegram_linked: boolean;
};
