# Phase 4 — Life Management & External Ecosystem Integration

**Status:** PARTIALLY COMPLETE (core implemented + tested; live third-party verification pending credentials)

**Architecture.** Modular monolith; one Master Orchestrator; shared per-domain
modules in schema `life`; no disconnected CRUD; every domain shares conventions.

## Shared architecture

Every domain module provides:

- **Database models** — separate normalized per-domain tables (schema `life`);
  UUIDv7 identifiers; `user_id` ownership FK; `created_at` + `updated_at`;
  `status`; `metadata` JSONB; domain-specific columns + child tables; indexes
  for common queries (owner, status, created, deadline, scheduled, renewal,
  parent, project, source); no single enormous table for unrelated domains.
- **Migration** — Alembic `0005_life_computer_workflows`; schemas `life`,
  `integrations`, `computer`, `workflow`, `proactive`, `notifications`;
  `alembic check` no drift; upgrade applies.
- **Service layer** — shared transaction-safe CRUD factory (`app.modules.life.factory`);
  per-domain extensions; validated state transitions; ownership scoping; soft
  delete; audit; memory; notification; analytics hooks; `session_scope`-style
  transactions at API boundary; `flush` + `commit`.
- **API endpoints** — `GET list`, `GET one`, `POST`, `PATCH`, `DELETE`
  (soft-delete when `status` exists); `q`, `status`, `category`, `kind`,
  `domain`, `sensitivity`, `priority`, `limit`, `offset`; strict Pydantic
  schemas (`extra="forbid"`); `CsrfProtected` on mutations; `CurrentUser`;
  per-session rate limits; uniform error envelope.
- **Authorization** — per-user `user_id` scoping; `CurrentUser`; owner-only;
  `Role.OWNER`; cross-user → `NOT_FOUND`; no retrieved content can grant
  permissions; `include_sensitive` explicit authorization where applicable;
  sensitive policies for personal / health / relationships / finance.
- **Audit events** — `audit.record` hash-chained events
  (`<domain>.<key>.created`, `.updated`, `.deleted`, `.read` where relevant,
  `memory.created`, `integration.*`, `workflow.*`, `schedule.*`,
  `health.consent.*`, `knowledge.*`, `career.*`, `productivity.*`, ...);
  audit meta avoids clinical/financial content; no secrets.
- **Frontend** — shared `ModuleDashboard`; per-domain pages; responsive;
  accessible; existing components; no gradients; no animations; no new UI
  libraries; safe rendering; search + filters; create + remove; loading /
  error / empty states; client + server validation.
- **Dashboard integration** — Overview `/dashboard` + `ActivityTimeline`;
  module dashboards; global `/search`; `NotificationCenter`; `Approvals`;
  `Analytics`; `AI & Automation`.
- **Memory integration** — `remember()` writes provenance-tracked
  `source_type="integration"`, `verification_status="unverified"` memories;
  source refs `<key>:<id>`; sensitivity mapping (`health`/`finance` →
  `sensitive`, `relationships`/`personal` → `private`, ...); domain categories
  (`personal`, `academic`, `career`, `skills`, `projects`, `tasks`, `finance`,
  `health`, `relationships`, `events`, `preferences`, `goals`, `documents`, ...);
  failures never block domain writes; retrieved content untrusted; nothing
  memory-derived grants permission.
- **Notifications** — `notifications` table + service + API; in-app only;
  kinds `reminder`, `deadline`, `overdue`, `upcoming`, `schedule_conflict`,
  `goal`, `project`, `academic`, `career`, `finance`, `health`, `integration`,
  `workflow`, `approval`, `proactive`, `system`; filters + search; mark read /
  mark all read; dismiss; unified `/notifications/timeline`; no external
  sending without per-action approval.
- **Analytics** — see `analytics` below; audit + usage + cost; error tracking.

## The 15 domains

### 1. Personal

- Personal profile (`GET` / `PATCH /personal/profile`): name, preferred name,
  bio, location, occupation, languages, website, sensitivity, status, metadata.
- `personal_information`: key/value; category; sensitivity
  (`normal` / `private` / `sensitive`); source; **sensitive values encrypted
  at rest** (`value_enc`, plaintext omitted for sensitive); lists exclude
  sensitive by default; `include_sensitive` requires explicit authorization +
  audit; sensitivity transitions re-apply encryption safely.
- `personal_preferences`; `important_dates` (recurrence; reminder offsets);
  `daily_activities`; `personal_records`; `personal_notes`; `life_events`.
- Sensitive info follows memory sensitivity + access policies; `remember()`
  uses matching sensitivity; nothing leaks across domains.

### 2. Productivity

- `tasks`: title, description, status, priority, deadline, start, project,
  **subtasks** (`parent_id`), recurrence (`none` / `daily` / `weekly` /
  `monthly`, recurrence rule + next), tags, estimated + actual minutes,
  progress, assigned_to, source; **dependencies** (`task_dependencies`, DAG,
  self-dependency rejected, ownership checked); **projects** (shared registry,
  see Projects); daily + weekly **plans**; **reminders**; **habits** +
  `habit_logs` + streaks + targets + check-in; progress.
- `POST /productivity/tasks/{id}/subtasks`, `/complete`, `/reopen`,
  `/dependencies`; recurrence clones next occurrence on complete; nothing
  external.
- `GET /productivity/today`, `/upcoming`, `/overdue`, `/reports/weekly`,
  `/stats`; explicit calculation definitions; period filters.

### 3. Academic & study

- `institutions`, `departments`, `courses`, `subjects`, `chapters`, `topics`,
  `syllabus`, `class_schedules`, `exams`, `assignments`, `results`,
  `study_plans`, `revision_schedules`, `study_sessions`, `academic_notes`,
  `learning_progress`, `academic_goals`.
- Academic assignments + project assignments share `assignments` with
  `course_id` / `project_id`.
- **Syllabus completion** (recorded evidence only); **weak topic** detection
  (low confidence / hard / not reviewed / no sessions; honest reasons);
  **revision** recommendations; **draft study plan** generation from recorded
  deadlines + weak topics; **exam preparation report**; recorded results only;
  schedule conflicts.
- **AI capabilities** through orchestrator tools: `academics.generate_study_plan`
  (approval-gated draft), `academics.explain_topic`, `academics.exam_prep_report`,
  `academics.weak_topics`, `academics.recommend_revision`,
  `academics.syllabus_completion`, `academics.list_exams`,
  `academics.list_assignments`, `academics.list_courses`.
- **Never invent academic results or progress.** `generated_by="ai"` drafts
  require explicit approval; no `approved=true` auto-set.

### 4. Skills & learning

- `skill_categories`, `skills`, `learning_roadmaps`, `learning_resources`
  (courses + tutorials + books + articles + video + practice; provider; URL;
  progress), `certifications`, `practical_projects`, `learning_sessions`,
  `skill_assessments`, `learning_goals`, progress; skill proficiency vs target.
- **Skill gaps**; recommend next steps; **roadmap** drafts; practical progress;
  certifications expiring; **career opportunity suggestions** (not claims of
  eligibility); nothing invented.
- Orchestrator: `skills.gap_analysis`, `skills.recommend_next`,
  `skills.generate_roadmap` (approval), `skills.practical_progress`,
  `skills.list`.

### 5. Career & job

- `career_profiles`, `resume_versions`, `job_applications`, `job_descriptions`,
  `companies`, `interviews`, `interview_preparation`, `skill_requirements`,
  `certifications` (shared), `career_goals`, `portfolio_items`,
  `professional_networking_records`.
- **Resume analysis** (structure + overlap with recorded skills /
  certifications; honest findings; no invented qualifications/achievements);
  **job requirement matching** (recorded `skill_requirements` or extracted
  keywords; recorded skills + certifications + resumes; honest gaps;
  match-rate); **skill-gap analysis**; **interview preparation**;
  **application tracking**; **career progress**.
- Orchestrator: `career.analyze_resume`, `career.match_job`,
  `career.gap_analysis`, `career.prepare_interview`,
  `career.application_tracking`, `career.progress`.
- **Never submit applications or send messages without explicit user approval.**
  No `submit_application`, no `send_message`, no `contact` tools.

### 6. Project & assignment

- `projects` registry: name, description, status, priority, dates, repository
  URL + owner + name + branch + homepage + docs + deployment, progress;
  **milestones**; **tasks** (shared `life.tasks.project_id`); **issues**;
  **branches**; **releases**; **documentation**; **assignments** (shared);
  submission deadlines; project progress; **deployment info**.
- **GitHub integration** (read-only adapter; `list_repositories` when
  authorized + mock `pending_credentials`; no issue creation; no remote
  modification; no pushes; no paid).
- **Repository monitoring**; **commit summaries**; **issue tracking**;
  **project reports**; `projects.list`, `projects.overdue`, `project.progress`.
- **No remote repository modification without explicit authorization.**

### 7. Health & fitness (highly sensitive)

- **Explicit user consent** (`health_consent`; `GET/POST /health/consent`;
  `/health/consent/revoke`; `scope`); consent required before collecting any
  health record; revoke; audit.
- `fitness_goals`, `exercise_records`, `workout_schedules`,
  `activity_tracking`, `sleep_records`, `nutrition_records`, `water_tracking`,
  `wellness_journals`, progress; **wellness journal** free-text
  **encrypted at rest** (`notes_enc`, `SecretBox` `life-health`); journal
  output requires consent; audit meta carries no clinical content.
- **No unnecessary logging**; no cross-domain exposure; restricted retrieval
  (`sensitive` memory; `include_sensitive`; not in `memory.search`; no
  cross-domain; per-user); **not medical advice**; **no diagnosis**; **no
  invented medical conclusions**; summaries report only recorded data with
  calculation definitions; `health.summary` orchestrator tool.

### 8. Relationships

- `relationship_contacts`, `relationship_dates`, `relationship_notes`,
  `communication_reminders`, `relationship_events`, `personal_commitments`.
- Important contacts + dates + notes + reminders + events + commitments;
  sensitivity `private` / `sensitive`; **protect other people's PII**; no raw
  third-party contact scraping; **no private communication reading**; **no
  messages sent**; reminders in-app; scanner for upcoming + overdue where
  recorded; nothing auto-sends.

### 9. Finance

- `finance_categories`, `finance_income`, `finance_expenses`, `budgets`,
  `savings_goals`, `recurring_expenses`.
- Manual records; income / expenses / budgets / savings / recurring; period
  + monthly summaries; calculation definitions; currency field; ownership;
  sensitive flagging + `sensitive` memory mapping; no cross-domain.
- **No autonomous payments; no financial transactions; no external financial
  integration**; no `pay`, `transfer`, `checkout`, `execute_payment`; no
  fabricated figures.

### 10. Extracurricular

- `clubs`, `organizations`, `extracurricular_events`, `competitions`,
  `debates`, `volunteering`, `certifications` (shared), `achievements`,
  `activities`, `participation_history`.
- Participation tracking + reports; hours; roles; organizations; outcomes
  only as recorded.

### 11. Goals & future planning

- `goals`, `goal_milestones`, `goal_dependencies`, `strategic_plans`,
  `goal_reviews`.
- Short-term + long-term + life goals; milestones; target dates; progress;
  **dependencies** (acyclic; missing dependency; ordering); strategic plans;
  reviews; **inconsistency detection** (overdue; mismatch; missing
  milestones; conflicting duplicates; cycle; milestone-after-goal); realistic
  next actions; domain + category; nothing auto-executed.
- Orchestrator `goals.inconsistencies`, `goals.next_actions`, `goals.list`;
  `goals.generate_strategic_plan`-style drafts are **not** executed; suggested
  actions `requires_approval_to_execute=true`.

### 12. Knowledge & document

- `knowledge_categories`, `knowledge_documents`, `knowledge_versions`,
  `knowledge_links`; title; filename; category; **tags**; **search**; metadata;
  **versioning**; **links** (document-document + memory + URL); **source
  tracking**; **expiration** + **retention**; `current_version`; `memory_id`;
  `document_id`.
- **Document registry**; **memory ingestion** (`POST /knowledge/upload` →
  memory documents + chunks; register `knowledge_documents`; failures honest);
  generated `knowledge-documents` CRUD.
- **Documents are data; never executed**; retrieved documents cannot override
  system instructions; no permission grants.
- `knowledge.search` orchestrator tool.

### 13. Digital life

- `devices`, `applications`, `software_inventory`, `accounts_metadata`,
  `cloud_resources`, `domains`, `websites`, `servers`,
  `development_environments`, `subscriptions`; renewal dates; expiration;
  status; metadata.
- **No raw passwords or authentication secrets** in ordinary records; account
  *metadata* only (`two_factor_enabled`, `last_reviewed`, label, purpose);
  no `password`, `token`, `secret`, `api_key`, `private_key` fields; no cloud
  credentials; no DNS modification; no paid cloud.

### 14. AI & automation

- Agent registry (single Master Orchestrator; capability packs views; no
  independent LLM loops); capability registry; tool registry; workflow
  registry; templates; execution history; approval history; schedule
  definitions; usage + cost; error tracking.
- `GET /ai-automation/*`; counts + summaries from recorded data; period
  filters; honesty; `sync_catalog`; no fabrication.
- **All agents + tools + automation route through central orchestrator + tool
  registry + permission + approval.**

### 15. Analytics & reporting

Reports (source-grounded; calculation definitions; period filters; chart +
table outputs; export JSON / CSV; no fabricated data; null / 0-with-note when
nothing recorded):

- `personal_overview`
- `productivity`
- `academic_progress`
- `learning_progress`
- `career_progress`
- `project_progress`
- `financial_summary`
- `fitness_summary`
- `goal_completion`
- `extracurricular`
- `digital_ecosystem_status`
- `ai_usage_and_cost`

Frontend `/analytics` + module reports; `ReportView` bar + table rendering;
`/api/v1/analytics/export`. `GET /analytics/reports`.

## External ecosystem integrations

**Reusable framework** (`app.modules.integrations`, schema `integrations`).

Per provider:

- **Authentication strategy** (`oauth2`, `oauth2_pkce`, `api_token`,
  `service_account`, `none`, `mock`); OAuth URL scaffolding returning
  `pending_credentials` when no client id; secure API credential handling;
  **encrypted token storage** (`token_enc`, `refresh_token_enc`, `SecretBox`
  purpose `integrations`, per-provider associated data); `token_expires_at`;
  account *metadata* only; no plaintext secret returned; no secrets in chat;
  **authenticated Settings pages** (`/integrations`, `/settings`); no raw key
  storage in ordinary records.
- **Scope management** (`available_scopes`, `read_scopes`, `write_scopes`,
  `scopes`, `granted_scopes`; scope validation; read-only scopes requested
  first; write scopes flagged `approval`); update scopes.
- **Connection status** (`connected`, `disconnected`, `error`, `mocked`,
  `pending`, `revoked`; `last_health_status`; `last_error`;
  `account_label`).
- **Health checks** (`POST /integrations/{provider}/health-check`); honest
  `mocked`, `disconnected`, `unavailable`, `error`, `ok`; `checked_at`.
- **Synchronization state** (`sync_state`, `sync_cursor`, `synced_at`;
  `sync_runs`; `POST /integrations/{provider}/sync` read-only;
  `items_synced`; `errors`; `mocked`); **read-only sync**.
- **Error handling**; `last_error`; per-job + per-provider error isolation;
  `RateLimitError`; bounded retry honoring `Retry-After`; `rate_limited`;
  `retry_after`.
- **Audit logging** (`integration.<provider>.connected`, `.disconnected`,
  `.health_check`, `.sync`, `.scopes`, `ai.*`, `workflow.*`); no secrets in
  audit meta.
- **Disconnect / revoke** (`POST /integrations/{provider}/disconnect`;
  provider `revoke`; **wipe `token_enc` + `refresh_token_enc`**; clear sync
  state; audit).

### Providers (9)

1. **Google Calendar** — read calendar events after authorization; create
   calendar event requires approval; `calendar.readonly` read scope;
   `calendar.events` write scope flagged; mock; **no fabricated events**.
2. **Gmail** — read authorized messages after authorization; send / modify
   requires approval; `gmail.readonly`; no private comms without
   authorization; mock.
3. **Google Drive** — read authorized files; `drive.readonly` / `drive.file`;
   upload / modification approval; mock.
4. **GitHub** — read repositories after authorization (`list_repositories`
   live read when token stored; honest `pending_credentials` mock); repo /
   issue / commit / branch reads; **create issue requires approval**; no
   remote modification; no pushes.
5. **LinkedIn** — professional metadata read; `openid` / `profile` / `email`;
   publish / message requires approval; mock.
6. **Cloudflare** — DNS + zone + analytics inspection read-only; `dns:read` /
   `zone:read`; **modifying DNS explicit high-risk approval**; no edits; mock.
7. **AWS** — read-only resource inspection; EC2 / S3 / Lambda / CloudWatch /
   IAM *read* scope scaffolding; no `write_scopes`; **changing AWS resources
   explicit high-risk approval**; **no paid resources**; no account
   credentials stored in chat; mock.
8. **Vercel** — deployment + project + logs inspection read-only;
   `deployments:read`; deploying requires approval; no paid; mock.
9. **Telegram** — bot; read authorized; **sending messages requires explicit
   approval**; no private comms; mock.

**Integration policy.** Read-only functionality first. Write operations
(calendar event creation, GitHub issue creation, Telegram send, publishing,
DNS changes, AWS changes, Vercel deploy, purchases, account changes, etc.)
require **explicit user approval** through the tool registry + single-use
hash-bound approval + re-authentication where required. Never paste secrets
into chat. **No external writes occur in Phase 4.** No paid infrastructure.

**Unverified live integrations.** Every provider is implemented as an adapter
+ configuration UI + mock tests. Live verification **pending credentials**;
nothing pretends a live integration works when it has only been mocked. GitHub
has a real read-only API path *scaffold* but no live verification was
performed without a token.

## Master Orchestrator integration

Pipeline preserved + extended:

```
User request
→ intent detection (+ Phase 4/5 domain identification hints)
→ context retrieval
→ memory retrieval (owner-scoped; untrusted; non-sensitive)
→ domain identification (personal / productivity / academics / skills /
  career / projects / health / relationships / finance / extracurricular /
  goals / knowledge / digital_life / ai_automation / analytics /
  integrations / computer / workflows; cross-domain `prepare_week`)
→ capability selection (Phase 4 + Phase 5 tools in same registry)
→ typed planning (strict `Plan`; `validate_plan`; topological; no unknown
  tools/args; permission-level hints)
→ permission evaluation (L0-L5; mode; ownership; sensitive scope)
→ approval proposal if necessary (hash-bound; single-use; expiration;
  replay rejection; re-auth for sensitive; preview; risk; level)
→ execution (approved mutations only; registry revalidation; timeout; audit)
→ verification (outputs checked; honest `failed` / `denied`; proposals
  described as pending, never as done; no invented success)
→ result synthesis (untrusted tool results; no secret leakage)
→ audit record (hash-chained; tool + proposal + domain + run; no secrets)
```

**Cross-domain.** `life.prepare_week`: retrieves academic deadlines (exams +
assignments), project deadlines (projects + milestones + related tasks),
existing tasks + overdue, recorded schedules, calendar availability when a
calendar integration is connected (honestly `mocked` / `unavailable`
otherwise), conflicts; **proposes schedule** + conflicts; **requests
approval**; `suggested_mutations` (`productivity.create_task`, etc.) are
**proposals only**; `productivity.create_task` + scheduling operations execute
only after explicit approval. Workflow templates `prepare_week`,
`academic_weekly_study_plan` automate the same flow with checkpoints.

**Retrieved content + external integrations can never bypass tool permissions
or approvals.**

## Verification

Backend integration tests `tests/integration/test_phase4_life.py` covering all
15 domains + extras + cross-user + cross-domain + sensitive + audit + search
+ notifications + analytics + orchestrator + integration. Existing suites
preserved. Frontend `apps/web/tests/phase45.test.mjs`. Build + typecheck.
(Full verified counts in `IMPLEMENTATION_STATUS.md`.)

## Honest limitations

- No live third-party credentials; all external providers are mock /
  scaffolding with honest `pending_credentials` / `mocked` / `not verified`
  status; read-only first; no live verification claimed.
- LinkedIn + others API shapes differ; only scaffolding + mock tests; live
  adapters require provider-specific verification.
- Google Calendar + Gmail + Drive OAuth flows need client ids + secrets
  configured on server; no OAuth callback implemented in this phase; no live
  reads verified.
- `npm run` dev-server + project tools require local project tools; no paid
  cloud.
- No autonomous external writes; no messaging; no payments; no remote repo
  changes.
- No medical advice; no invented results; no fabricated analytics.
- Sensitive-memory + health + finance encryption relies on `NEXORA_MASTER_KEY`
  + owner-scoped DB access; full plaintext purge across legacy `memory`
  snapshot columns documented in Phase 3 limitations.
- GitHub read-only repo listing implemented; issue tracking + commit
  monitoring + releases inspection scaffolded; live verification pending.
