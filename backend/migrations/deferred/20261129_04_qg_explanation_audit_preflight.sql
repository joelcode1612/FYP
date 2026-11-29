-- Preflight for 20261129_04_qg_explanation_audit.sql
--
-- READ-ONLY. Every statement below is a SELECT. Run this first, as the same
-- role that would apply the migration, and attach the output to the approval
-- record. Nothing here changes the database.
--
-- Why a preflight exists at all: the migration is additive and idempotent, so
-- the risk is not a failed CREATE — it is applying it into a state nobody
-- checked. The checks below answer, in order:
--   1. does the target schema exist, and who owns it?
--   2. can the applying role create in it? (no self-grant is permitted)
--   3. is any target object already present, and in what state?
--   4. does the schema already expose these rows to roles that should not see them?

\echo '=== 1. schema identity and owner ==='
SELECT n.nspname                     AS schema,
       pg_get_userbyid(n.nspowner)   AS owner,
       n.nspacl::text                AS acl
  FROM pg_namespace n
 WHERE n.nspname = 'project1_ai';

\echo '=== 2. create privilege of the applying role (must be true) ==='
SELECT current_user                                              AS applying_role,
       has_schema_privilege(current_user, 'project1_ai', 'CREATE') AS can_create,
       has_schema_privilege(current_user, 'project1_ai', 'USAGE')  AS can_use;

\echo '=== 3. roles that hold any privilege on the schema ==='
SELECT r.rolname,
       has_schema_privilege(r.rolname, 'project1_ai', 'USAGE')  AS usage,
       has_schema_privilege(r.rolname, 'project1_ai', 'CREATE') AS create_
  FROM pg_roles r
 WHERE r.rolname NOT LIKE 'pg\_%'
   AND (has_schema_privilege(r.rolname, 'project1_ai', 'USAGE')
        OR has_schema_privilege(r.rolname, 'project1_ai', 'CREATE'))
 ORDER BY r.rolname;

\echo '=== 4. target objects already present (all four should be absent before a first apply) ==='
SELECT c.relkind,
       c.relname,
       pg_get_userbyid(c.relowner) AS owner,
       c.relrowsecurity            AS rls_enabled,
       c.relforcerowsecurity       AS rls_forced
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE n.nspname = 'project1_ai'
   AND c.relname IN ('qg_explanation_audit',
                     'qg_explanation_audit_events',
                     'qg_explanation_view_state')
 ORDER BY c.relname;

SELECT p.proname, pg_get_userbyid(p.proowner) AS owner
  FROM pg_proc p
  JOIN pg_namespace n ON n.oid = p.pronamespace
 WHERE n.nspname = 'project1_ai'
   AND p.proname = 'deny_mutation_qg_explanation';

\echo '=== 5. row counts of the neighbouring stores (context, not a gate) ==='
-- These tables are FORCE ROW LEVEL SECURITY, so an unbound count is a FALSE
-- ZERO: as p1ai_engine with no actor, explanation_results reads 0 while holding
-- 1 row. The actor below is the owner these stores were written for; substitute
-- the real one, or the number means nothing.
SELECT set_config('project1.actor_id',
                  '32ef694a-69b0-4863-a77f-b9cf6c056b56', false) AS actor_bound;
SELECT 'project1_ai.explanation_results' AS relation, count(*) AS rows
  FROM project1_ai.explanation_results
UNION ALL
SELECT 'project1_ai.bdj_results', count(*) FROM project1_ai.bdj_results
UNION ALL
SELECT 'project1_ai.qg_dispatch_outcomes', count(*) FROM project1_ai.qg_dispatch_outcomes;

\echo '=== 6. RLS posture of the sibling audit tables this schema should mirror ==='
SELECT c.relname,
       c.relrowsecurity      AS rls_enabled,
       c.relforcerowsecurity AS rls_forced,
       (SELECT count(*) FROM pg_policy p WHERE p.polrelid = c.oid) AS policies
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE n.nspname = 'project1_ai'
   AND c.relname IN ('explanation_results', 'bdj_results', 'bdj_objective_dispositions')
 ORDER BY c.relname;

-- INTERPRETATION
--   * check 2 must return can_create = true. If it is false, stop: granting it
--     to the applying role is a privilege change that this package does not
--     perform and no agent identity may self-grant.
--   * check 4 returning rows means a previous apply exists; the migration is
--     idempotent, but record the prior state before re-running it.
--   * check 6 is the known gap: the reviewed candidate creates both audit tables
--     WITHOUT row-level security, while every sibling store is owner-scoped and
--     forced. Applying it as-is exposes every owner's audit rows to any role
--     holding USAGE on project1_ai. Decide explicitly before applying; see the
--     DBA package in deliverables/gstack/reporting-module-integration-2026-11-30.md.
