# NEXORA — Database Design

**Engine:** PostgreSQL 18 + pgvector 0.8.x (0.8.1 native, 0.8.7 image — ADR-015) · **Access:** SQLAlchemy 2.1 async + Alembic · **Status:** In progress

---

## 1. Design principles

1. **One database, many schemas.** Each domain owns a Postgres schema (`core`, `memory`, `prod`, `acad`, `skill`, `career`, `proj`, `health`, `rel`, `fin`, `extra`, `goal`, `kb`, `ai`, `ops`, `report`, `auto`, `device`). Cross-schema joins are allowed only in reporting views, never in module code.
2. **UUIDv7 primary keys.** Time-sortable, index-friendly, safe to expose. Generated in Python (`uuid6`-style helper) so IDs are available before flush.
3. **`timestamptz` everywhere**, UTC. User-local "today" is derived, never stored as a naive timestamp.
4. **Soft delete for user-authored content** (`deleted_at`), hard delete for secrets and for GDPR-style erasure. Both audited.
5. **Provenance on every memory-bearing row**: `source`, `confidence`, `verification_status`.
6. **No enum types in Postgres.** Use `text` + `CHECK` constraints — enums are painful to migrate.
7. **JSONB only for genuinely open shapes** (tool args, report payloads, provider metadata), never as an excuse to skip modeling.

---

## 2. Schema map

```mermaid
erDiagram
    USERS ||--o{ SESSIONS : has
    USERS ||--o{ MEMORY_ITEMS : owns
    USERS ||--o{ TASKS : owns
    USERS ||--o{ CONVERSATIONS : has
    CONVERSATIONS ||--o{ MESSAGES : contains
    MESSAGES ||--o{ AGENT_RUNS : triggers
    AGENT_RUNS ||--o{ AGENT_STEPS : contains
    AGENT_RUNS ||--o{ LLM_CALLS : makes
    AGENT_RUNS ||--o{ ACTION_PROPOSALS : produces
    ACTION_PROPOSALS ||--o{ APPROVALS : gated_by
    MEMORY_ITEMS ||--o{ MEMORY_VERSIONS : versioned_as
    MEMORY_ITEMS ||--o{ MEMORY_LINKS : links
    DOCUMENTS ||--o{ DOCUMENT_CHUNKS : split_into
    DOCUMENT_CHUNKS ||--o{ MEMORY_ITEMS : cites
    PROJECTS ||--o{ MILESTONES : has
    SUBJECTS ||--o{ SYLLABUS_TOPICS : has
    GOALS ||--o{ MILESTONES_GOAL : has
    TASKS }o--o| PROJECTS : belongs_to
    JOBS ||--o{ JOB_RUNS : executes
    DEVICES ||--o{ DEVICE_ACTIONS : receives
```

---

## 3. Core schema (`core`)

### 3.1 `users`
Single-user by design, but modeled as a table so household/multi-device is a config change, not a migration.

| Column | Type | Notes |
|--------|------|-------|
| `id` | uuid PK | |
| `email` | citext UNIQUE | login identifier |
| `display_name` | text | |
| `password_hash` | text | Argon2id |
| `totp_secret_enc` | bytea NULL | encrypted, optional 2FA |
| `role` | text | `owner` (only role in v0.1) |
| `is_active` | bool | |
| `failed_attempts` | int | lockout counter |
| `locked_until` | timestamptz NULL | |
| `last_login_at` | timestamptz NULL | |
| `created_at` / `updated_at` | timestamptz | |

### 3.2 `sessions`
| Column | Type | Notes |
|--------|------|-------|
| `id` | uuid PK | |
| `user_id` | uuid FK | |
| `token_hash` | text UNIQUE | SHA-256 of the opaque session token; raw token only in httpOnly cookie |
| `csrf_secret` | text | double-submit token |
| `user_agent`, `ip_hash` | text | IP stored hashed, not raw |
| `expires_at` | timestamptz | sliding 7 d, absolute 30 d |
| `revoked_at` | timestamptz NULL | |
| `last_seen_at` | timestamptz | |

### 3.3 `user_settings`
Key/value with typed validation: `timezone` (IANA), `locale`, `theme`, `operating_mode` (`manual|assisted|autonomous`), `autonomy_paused` (bool), `daily_brief_time`, `week_start`, `currency`, `units`.

### 3.4 `api_tokens`
Hashed device/automation tokens with `scopes text[]`, `expires_at`, `last_used_at`, `revoked_at`. Used by the local agent and Telegram webhook.

### 3.5 `audit_log` (append-only)
| Column | Type | Notes |
|--------|------|-------|
| `id` | bigserial PK | |
| `occurred_at` | timestamptz | |
| `actor_type` | text | `user` \| `agent` \| `system` \| `device` |
| `actor_id` | text | |
| `action` | text | `task.create`, `tool.invoke`, `auth.login` |
| `target_type`, `target_id` | text | |
| `level` | smallint | 0–5 |
| `outcome` | text | `allowed` \| `denied` \| `failed` |
| `request_id`, `run_id` | uuid NULL | |
| `metadata` | jsonb | redacted payload |
| `prev_hash`, `row_hash` | text | hash chain for tamper evidence |

Indexes: `(occurred_at DESC)`, `(actor_id, occurred_at)`, `(action, occurred_at)`.
Revoke `UPDATE`/`DELETE` from the app role; only a maintenance role may archive.

---

## 4. AI schema (`ai`) — implemented in Phase 3

### 4.1 `providers`
`name` (PK, `openai|anthropic|openai_compatible|fake`), `base_url`, `api_key_enc` (bytea, AES-GCM), `is_enabled`, `health_status` (`unknown|ok|error`), `last_checked_at`, `notes`, `created_at`, `updated_at`.

> Keys are encrypted with a key derived from `NEXORA_MASTER_KEY` (32 bytes). Plaintext keys never touch the DB, logs, or API responses (`configured` + `••••last4` only).

### 4.2 `models`
`id` (UUIDv7), `provider_name` (FK → `providers.name`), `model_id`, `display_name`, `context_window`, `max_output`, `supports_tools`, `supports_vision`, `supports_json`, `input_cost_per_mtok`, `output_cost_per_mtok` (nullable → unpriced), `tier` (`fast|standard|reasoning`), `is_default`, `is_enabled`, `metadata jsonb`. Unique on `(provider_name, model_id)`.

### 4.3 `conversations` / `messages`
`conversations`: `id`, `user_id`, `title`, `mode`, `pinned`, `archived_at`, `token_count`, `cost_usd`, `last_message_at`, `created_at`, `updated_at`.
`messages`: `id`, `conversation_id`, `run_id`, `role` (`user|assistant|system|tool`), `content`, `citations jsonb`, `attachments jsonb`, `token_in/out`, `model_id`, `created_at`.

### 4.4 `agent_runs` / `agent_steps`
`agent_runs`: `id`, `conversation_id`, `user_id`, `trigger` (`chat|schedule|monitor|api`), `mode`, `status` (`queued|planning|executing|awaiting_approval|completed|failed|cancelled`), `intent`, `packs text[]`, `plan jsonb`, `warnings jsonb`, `error_code`, `model_id`, `token_in/out`, `cost_usd`, `started_at`, `finished_at`, `created_at`.
`agent_steps`: `id`, `run_id`, `seq`, `kind` (`plan|tool|llm|verify|synthesis`), `tool`, `status`, `level`, `input jsonb`, `output jsonb`, `duration_ms`, `error_code`, `created_at`. Unique `(run_id, seq)`.

### 4.5 `llm_calls`
`id`, `run_id`, `provider`, `model_id`, `purpose` (`plan|synthesize|classify`), `prompt_tokens`, `completion_tokens`, `cost_usd`, `latency_ms`, `status` (`ok|error`), `error_code`, `created_at`.

### 4.6 `action_proposals` / `approvals` / `tool_executions`
`action_proposals`: `id`, `run_id`, `conversation_id`, `user_id`, `tool`, `args jsonb`, `args_hash` (sha256 of tool + canonical args), `level`, `status` (`pending|approved|rejected|executed|failed|expired`), `preview_md`, `risk` (`low|medium|high|critical`), `expires_at`, `approved_at`, `rejected_at`, `executed_at`, `result jsonb`, `error_code`, `created_at`.
`approvals`: `id`, `proposal_id` (unique — one decision per proposal), `user_id`, `decision`, `args_hash`, `reauth_used bool`, `note`, `created_at`.
`tool_executions`: `id`, `proposal_id`, `run_id`, `user_id`, `tool`, `args_hash`, `status` (`ok|error|denied`), `result jsonb`, `error_code`, `duration_ms`, `created_at`.

### 4.7 `usage_daily`
`user_id` + `day` (composite PK), `calls`, `prompt_tokens`, `completion_tokens`, `cost_usd`, `updated_at`. Upserted on every successful LLM call; backs the cost dashboard and budget guards.

---

## 5. Memory schema (`memory`)

### 5.1 `memory_items` (the heart)
| Column | Type | Notes |
|--------|------|-------|
| `id` | uuid PK | |
| `user_id` | uuid FK | |
| `kind` | text | `fact` \| `preference` \| `event` \| `goal` \| `skill` \| `relationship` \| `health` \| `finance` \| `note` \| `insight` |
| `domain` | text | maps to module (`academic`, `career`, …) |
| `title` | text | short label |
| `content` | text | the fact, in natural language |
| `structured` | jsonb | optional typed payload (e.g. `{"exam":"Physics","date":"2026-12-19"}`) |
| `source` | text | `user` \| `import` \| `ai` \| `integration:<name>` \| `document:<id>` |
| `source_ref` | text NULL | external ID or document chunk |
| `verification_status` | text | `confirmed` \| `unverified` \| `disputed` \| `rejected` |
| `confidence` | numeric(3,2) | 0.00–1.00, required for `ai` source |
| `sensitivity` | text | `normal` \| `private` \| `sensitive` \| `health` \| `financial` |
| `valid_from`, `valid_to` | timestamptz NULL | temporal facts |
| `superseded_by` | uuid NULL | version chain head pointer |
| `embedding` | vector(1536) NULL | pgvector |
| `search_tsv` | tsvector | generated from title+content |
| `access_count`, `last_accessed_at` | | retrieval analytics |
| `created_at`, `updated_at`, `deleted_at` | | |

Indexes:
- HNSW on `embedding` (`vector_cosine_ops`, `m=16`, `ef_construction=64`)
- GIN on `search_tsv`
- `(user_id, domain, kind) WHERE deleted_at IS NULL`
- `(verification_status)` partial where `= 'unverified'`

**Write policy:** AI-sourced items are inserted with `verification_status='unverified'` and `confidence < 0.8` unless the user explicitly confirmed. Promotion to `confirmed` requires a user action recorded in `audit_log`.

### 5.2 `memory_versions`
`id`, `memory_id`, `version`, `snapshot jsonb`, `changed_by`, `change_reason`, `created_at`. Append-only; supports diff and rollback.

### 5.3 `memory_links`
`id`, `from_id`, `to_id`, `relation` (`related|part_of|caused_by|contradicts|supersedes`), `weight`. Powers graph-style retrieval.

### 5.4 `memory_scopes`
`memory_id`, `scope` (`chat|academic|health|finance|report|export`), `access` (`read|write`). Enforces that, e.g., the Financial pack cannot read health memories.

### 5.5 `documents` / `document_chunks`
`documents`: `id`, `title`, `path` (local, never uploaded by default), `mime`, `size_bytes`, `sha256`, `source_type`, `sensitivity`, `ingested_at`, `metadata jsonb`.
`document_chunks`: `id`, `document_id`, `ordinal`, `text`, `token_count`, `embedding vector(1536)`, `page`, `char_start`, `char_end`.

### 5.6 Retrieval (hybrid)
```sql
WITH sem AS (
  SELECT id, 1 - (embedding <=> $1) AS score FROM memory.memory_items
  WHERE user_id = $2 AND deleted_at IS NULL AND embedding IS NOT NULL
  ORDER BY embedding <=> $1 LIMIT 40
),
lex AS (
  SELECT id, ts_rank_cd(search_tsv, websearch_to_tsquery('english', $3)) AS score
  FROM memory.memory_items
  WHERE user_id = $2 AND deleted_at IS NULL AND search_tsv @@ websearch_to_tsquery('english', $3)
  ORDER BY score DESC LIMIT 40
)
SELECT id, COALESCE(s.score,0)*0.65 + COALESCE(l.score,0)*0.35 AS final
FROM sem s FULL JOIN lex l USING (id) ORDER BY final DESC LIMIT $4;
```
Recency and verification status apply as multipliers in Python (documented, testable), not as opaque SQL.

---

## 6. Life-module schemas

Each table carries `id`, `user_id`, `created_at`, `updated_at`, `deleted_at` unless stated. Only distinguishing columns are listed.

### `prod` — productivity
| Table | Key columns |
|-------|-------------|
| `tasks` | `title`, `description`, `status`(`todo|doing|blocked|done|cancelled`), `priority`(1–5), `due_at`, `scheduled_for`, `estimate_min`, `actual_min`, `project_id`, `goal_id`, `parent_task_id`, `tags text[]`, `recurrence` (RFC 5545 subset, jsonb), `completed_at`, `source` |
| `task_dependencies` | `task_id`, `depends_on_id`, `kind`(`blocks|relates`) |
| `time_entries` | `task_id`, `started_at`, `ended_at`, `duration_min`, `note`, `billable` |
| `focus_sessions` | `task_id`, `planned_min`, `actual_min`, `interruptions`, `started_at`, `ended_at`, `mode`(`pomodoro|deep|sprint`) |
| `habits` | `name`, `cadence`(`daily|weekly|custom`), `target_per_period`, `unit`, `archived_at` |
| `habit_logs` | `habit_id`, `logged_for date`, `value`, `note` — UNIQUE(`habit_id`,`logged_for`) |
| `calendar_events` | `title`, `starts_at`, `ends_at`, `all_day`, `location`, `recurrence`, `external_id`, `source`(`local|caldav|google`) |
| `calendar_sources` | `kind`, `config jsonb` (no secrets — refs to vault) |

### `acad` — academic
| Table | Key columns |
|-------|-------------|
| `institutions` | `name`, `type`, `start_date`, `end_date` |
| `subjects` | `institution_id`, `name`, `code`, `credits`, `term`, `instructor`, `target_grade` |
| `syllabi` | `subject_id`, `version`, `source_document_id` |
| `syllabus_topics` | `syllabus_id`, `parent_id`, `title`, `weight`, `order_index`, `est_hours` |
| `topic_progress` | `topic_id`, `status`(`not_started|learning|reviewed|mastered`), `confidence`(1–5), `last_studied_at` |
| `study_plans` | `subject_id`, `exam_id`, `starts_on`, `ends_on`, `generated_by` |
| `study_blocks` | `plan_id`, `topic_id`, `starts_at`, `ends_at`, `status` |
| `study_sessions` | `subject_id`, `topic_id`, `started_at`, `duration_min`, `focus_score`, `notes` |
| `assignments` | `subject_id`, `title`, `due_at`, `status`, `weight`, `grade`, `submission_ref` |
| `exams` | `subject_id`, `title`, `held_at`, `type`(`quiz|midterm|final|practical`), `weight`, `room` |
| `exam_results` | `exam_id`, `score`, `max_score`, `grade`, `percentile`, `recorded_at` |
| `grade_scales` | `institution_id`, `bands jsonb` |

### `skill` — skills
`skills`(`name`, `category`, `target_level`), `skill_levels`(`skill_id`, `level`(1–5), `assessed_at`, `evidence`), `roadmaps`(`skill_id`, `title`, `source`), `roadmap_steps`(`roadmap_id`, `order_index`, `title`, `resource_url`, `est_hours`, `status`), `courses`(`title`, `provider`, `url`, `total_hours`, `status`, `certificate_id`), `course_progress`(`course_id`, `module`, `completed_at`, `hours`), `certifications`(`name`, `issuer`, `issued_on`, `expires_on`, `credential_id`, `document_id`), `practice_logs`(`skill_id`, `duration_min`, `difficulty`, `notes`).

### `career`
`career_goals`(`title`, `horizon`, `target_date`, `status`), `job_applications`(`company`, `role`, `url`, `stage`(`saved|applied|screening|interview|offer|rejected`), `applied_on`, `salary_range`, `notes`), `interviews`(`application_id`, `round`, `scheduled_at`, `format`, `prep_notes`, `outcome`), `resumes`(`title`, `version`, `content_md`, `document_id`), `portfolio_items`(`title`, `url`, `repo_url`, `description`, `tags`).

### `proj` — projects
`projects`(`name`, `slug`, `status`(`idea|active|paused|shipped|archived`), `description`, `repo_url`, `started_on`, `target_date`, `health`), `milestones`(`project_id`, `title`, `due_at`, `status`, `order_index`), `issues`(`project_id`, `external_id`, `title`, `state`, `labels text[]`, `url`), `deployments`(`project_id`, `environment`, `version`, `status`, `deployed_at`, `url`), `project_links`(`project_id`, `kind`, `url`).

### `health` — highly sensitive
`exercises`(`name`, `type`, `muscle_group`), `workouts`(`started_at`, `duration_min`, `type`, `notes`), `workout_sets`(`workout_id`, `exercise_id`, `reps`, `weight_kg`, `sets`), `sleep_records`(`date`, `bedtime`, `wake_time`, `duration_min`, `quality`(1–5), `notes`), `nutrition_logs`(`logged_at`, `meal`, `description`, `calories`, `protein_g`, `carbs_g`, `fat_g`), `water_logs`(`logged_at`, `ml`), `body_metrics`(`date`, `weight_kg`, `body_fat_pct`, `resting_hr`, `notes`), `health_records`(`title`, `record_type`, `recorded_on`, `document_id`, `notes`).

> All `health` rows are `sensitivity='health'`, encrypted-at-rest at the column level for free-text notes, and excluded from cloud sync by default.

### `rel` — relationships
`contacts`(`name`, `relationship`, `birthday date`, `phone_enc`, `email_enc`, `notes`, `last_contacted_at`, `cadence_days`), `interactions`(`contact_id`, `occurred_at`, `channel`, `summary`), `commitments`(`contact_id`, `description`, `due_at`, `status`), `important_dates`(`contact_id NULL`, `title`, `date`, `recurrence`, `remind_days_before`).

### `fin` — financial
`accounts`(`name`, `type`, `currency`, `opening_balance`, `is_active`), `categories`(`name`, `kind`(`income|expense`), `parent_id`), `transactions`(`account_id`, `category_id`, `occurred_on`, `amount numeric(14,2)`, `currency`, `description`, `method`, `external_ref`), `budgets`(`period_start`, `period_end`, `name`), `budget_lines`(`budget_id`, `category_id`, `planned_amount`), `savings_goals`(`name`, `target_amount`, `target_date`, `saved_amount`), `subscriptions`(`name`, `amount`, `currency`, `cadence`, `next_charge_on`, `status`, `cancel_url`).

> **Policy:** NEXORA is read/record only. No table, endpoint, or tool can initiate a payment. Any future bank integration is read-only sync.

### `extra` — extracurricular
`activities`(`name`, `category`(`club|debate|volunteering|competition|event`), `role`, `starts_on`, `ends_on`, `status`), `achievements`(`title`, `activity_id`, `date`, `rank`, `description`, `document_id`), `certificates`(`title`, `issuer`, `issued_on`, `document_id`, `verify_url`).

### `goal` — future planning
`goals`(`title`, `description`, `horizon`(`short|long`), `category`, `target_date`, `status`, `progress_pct`, `parent_goal_id`), `goal_milestones`(`goal_id`, `title`, `due_at`, `status`), `goal_dependencies`(`goal_id`, `depends_on_id`, `kind`), `life_milestones`(`title`, `target_date`, `achieved_on`, `notes`).

### `kb` — knowledge
`notes`(`title`, `content_md`, `tags text[]`, `folder`, `pinned`, `document_id`), `collections`(`name`, `description`), `collection_items`(`collection_id`, `item_type`, `item_id`), `research_queries`(`query`, `results jsonb`, `run_id`).

---

## 7. Ops schemas

### `auto` — automation
`automations`(`name`, `trigger` jsonb, `action` jsonb, `mode`, `enabled`, `requires_approval`, `boundaries jsonb`, `last_run_at`, `next_run_at`), `jobs`(`name`, `handler`, `schedule_cron`, `payload jsonb`, `enabled`, `max_runtime_s`, `last_status`), `job_runs`(`job_id`, `started_at`, `finished_at`, `status`, `output`, `error`), `notifications`(`title`, `body`, `channel`, `read_at`, `priority`, `link`).

### `device` — local control
`devices`(`name`, `platform`, `fingerprint`, `token_hash`, `capabilities text[]`, `last_seen_at`, `revoked_at`), `device_actions`(`device_id`, `action`, `args jsonb`, `level`, `status`(`queued|sent|running|done|failed|expired`), `result jsonb`, `requested_by`, `expires_at`), `screenshots`(`device_id`, `path`, `sha256`, `captured_at`, `action_id`) — metadata only, files stay on disk.

### `report`
`metric_definitions`(`key`, `name`, `description`, `formula_md`, `inputs jsonb`, `unit`, `direction`, `version`) — **no metric exists in the UI without a row here**, `metric_samples`(`metric_key`, `period_start`, `period_end`, `value`, `sample_size`, `computed_at`), `reports`(`type`(`daily|weekly|monthly|yearly|custom`), `period_start`, `period_end`, `status`, `payload jsonb`, `generated_by_run`, `document_id`).

### `ops`
`idempotency_keys`(`key`, `endpoint`, `request_hash`, `response_code`, `response_body`, `created_at`, `expires_at`), `feature_flags`(`key`, `enabled`, `rollout`), `backups`(`path`, `size_bytes`, `sha256`, `created_at`, `verified_at`).

---

## 8. Reporting views (read-only, cross-schema)

`report.v_task_completion` — completion rate per period, with `completed / (completed + overdue)` documented in `metric_definitions`.
`report.v_study_hours` — sums `acad.study_sessions.duration_min`.
`report.v_habit_consistency` — `logged_days / expected_days` over the window.
`report.v_spend_by_category` — joins `fin.transactions` + `fin.categories`.

Every view is paired with a `metric_definitions.formula_md` string shown in the UI tooltip. No composite "score" without a published formula.

---

## 9. Migrations and data lifecycle

- **Alembic**, one head, autogenerate reviewed by hand. No `create_all` in production paths.
- **Seed** (`scripts/seed.py`): default categories, grade scales, metric definitions, agent packs, model catalog (costs marked `unverified` until the user confirms pricing).
- **Retention:** `audit_log` 2 years; `llm_calls` 180 days; `screenshots` 30 days; `job_runs` 90 days. Configurable, enforced by a worker job.
- **Backup:** nightly `pg_dump` (custom format) to `G:\NEXORA\backups`, checksum verified, 14-day rotation. Restore drill documented in `DEPLOYMENT_GUIDE.md`.
- **Export:** per-domain JSON + Markdown export; full export includes memory provenance but never secrets.
- **Deletion:** `DELETE /api/v1/privacy/erase` removes user data in dependency order and writes a tombstone audit row.

---

## 10. Sizing estimate

| Data | 1 year, single user | Notes |
|------|---------------------|-------|
| Tasks/events/time entries | ~50 MB | |
| Memory items | ~20k rows, ~120 MB with embeddings (1536-dim float32 ≈ 6 KB/row) | |
| Documents/chunks | 5k docs → 100k chunks ≈ 600 MB vectors | Biggest growth vector |
| LLM call logs | ~200 MB | Prunable |
| Health/finance | < 20 MB | |
| **Total** | **~1 GB** | Comfortable on 26 GB free |

Embedding storage dominates. Mitigation: 1024-dim embeddings for bulk document chunks, 1536 only for curated memory items.
