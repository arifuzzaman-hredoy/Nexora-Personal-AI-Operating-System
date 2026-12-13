# MISSION 23 — LIFE MANAGEMENT

**Status:** PARTIAL (two concrete gaps fixed; broader analytics gaps remain)
**Date:** 2026-12-10
**No commit, push or deploy.**

---

## 1. Objective

Connect the existing life-management engine end to end: a generated study plan must
be approvable and become real work, and finance analytics must report real
categories instead of a placeholder. Everything stays owner-scoped and grounded in
recorded data.

---

## 2. Audit findings

| Finding | Impact |
|---|---|
| Study-plan generation saved a draft that could never be applied | The feature dead-ended; users had to create tasks manually. |
| `finance_report` hard-coded every expense to `uncategorized` | Category breakdown was misleading. |
| No habit/milestone analytics | Reporting gap. |
| Generic CRUD/analytics worked but was spread across many domains | No new duplication was needed. |

---

## 3. What was implemented

### 3.1 Study plan approval → real tasks

New endpoint: `POST /api/v1/academics/study-plans/{plan_id}/apply`

- owner-scoped lookup (`404` for another owner or deleted plan);
- rejects a plan with no dated schedule blocks (`EMPTY_STUDY_PLAN`);
- caps materialisation at 500 blocks (`STUDY_PLAN_TOO_LARGE`);
- one productivity `Task` per scheduled block:
  - title `"<focus> (<duration> min)"`,
  - deadline = day at 20:00 UTC,
  - estimated minutes clamped to 5–240,
  - tags `["study-plan", "<plan-id>"]`,
  - `source="study_plan"`, `meta` carries plan id and kind;
- marks the plan `approved=true`, `status="active"`, stores
  `meta.applied_task_count`;
- **idempotent**: a second call returns `tasks_created=0`,
  `already_applied=true`, and never duplicates tasks;
- audit event `academics.study_plan.applied` with the created count.

No progress, grade or completion is invented.

### 3.2 Finance categories

`app/modules/analytics/service.py` now loads the owner's `FinanceCategory` rows and
maps `category_id → name`; expenses without a category fall back to
`uncategorized`. The report gains a `by_category` map, and the chart/definitions
remain grounded in recorded amounts.

### 3.3 Existing behaviour preserved

- Generic domain CRUD, owner isolation, soft delete and audit are unchanged.
- Deterministic reports still state their calculation definitions and use `null`/0
  with a note when data is missing.
- No payment, bank sync or fabricated figure was added.

---

## 4. Tests

`tests/integration/test_phase4_life.py::test_study_plan_approval_materializes_tasks_once`

- draft starts `approved=false`, `status=draft`;
- apply creates ≥1 task;
- tasks are discoverable via `/productivity/tasks` with the `study-plan` tag;
- second apply creates no duplicates and reports `already_applied`;
- existing Phase 4 life suite still passes.

Finance category mapping is covered indirectly by the analytics report tests and the
life suite; a dedicated category assertion should be added when the report endpoint
is exercised with seeded categories.

---

## 5. Limitations

1. **No UI button for apply.** The endpoint is available (and documented), but the
   generic academics page does not expose "Approve & create tasks". This is the main
   remaining product gap for Mission 23.
2. Habit and milestone analytics are still missing.
3. Finance amounts may mix currencies; totals are not currency-normalised (existing
   behaviour, unchanged).
4. Applying a plan creates tasks but does not schedule calendar blocks or study
   sessions.
5. No recurring plan application; each plan is applied once.
6. Timezone for task deadlines is fixed at 20:00 UTC; per-owner timezone is not
   applied.

---

## 6. Files

- `apps/api/app/modules/life/academic_extra.py`
- `apps/api/app/modules/analytics/service.py`
- `apps/api/tests/integration/test_phase4_life.py`
