-- Monitoring DB roles. Idempotent: rerun after every deploy that changes the
-- schema, and after `make db-reset` in dev (dropped tables lose their grants).
--
-- Run through `make -C devops monitoring-db-roles` (prod) or
-- `make -C devops monitoring-dev-db-roles` (dev), which prepend:
--   \set grafana_password '...'
--   \set exporter_password '...'
--
-- grafana_ro        Grafana's PostgreSQL datasource. Column-level SELECT on the
--                   statistics it charts; no message text, passwords, tokens,
--                   AI keys, model outputs or AI cost (cost stays in the admin
--                   console, system key only). Read-only, 30 s statement limit.
-- postgres_exporter postgres_exporter, built-in pg_monitor only.
\set ON_ERROR_STOP on

SELECT 'CREATE ROLE grafana_ro LOGIN'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') \gexec
SELECT 'CREATE ROLE postgres_exporter LOGIN'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'postgres_exporter') \gexec

ALTER ROLE grafana_ro WITH LOGIN PASSWORD :'grafana_password' CONNECTION LIMIT 5;
ALTER ROLE grafana_ro SET default_transaction_read_only = on;
ALTER ROLE grafana_ro SET statement_timeout = '30s';
ALTER ROLE postgres_exporter WITH LOGIN PASSWORD :'exporter_password' CONNECTION LIMIT 3;
ALTER ROLE postgres_exporter SET statement_timeout = '10s';
GRANT pg_monitor TO postgres_exporter;

SELECT format('GRANT CONNECT ON DATABASE %I TO grafana_ro, postgres_exporter', current_database()) \gexec
GRANT USAGE ON SCHEMA public TO grafana_ro;

-- Start from nothing so a column dropped from this list loses its grant.
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM grafana_ro;

GRANT SELECT (
  id, teacher_id, course_id, stage, task, model_id, credential_source,
  started_at, finished_at, status, error_reason, http_status, latency_ms,
  input_tokens, output_tokens, total_tokens, reasoning_tokens, cached_tokens,
  actual_model, provider_name, finish_reason
) ON ai_usage_events TO grafana_ro;
GRANT SELECT (id, account_id, name, role, created_at) ON users TO grafana_ro;
GRANT SELECT (id, name, created_by, created_at) ON courses TO grafana_ro;
GRANT SELECT (id, course_id, title, stage, created_at) ON topics TO grafana_ro;
GRANT SELECT (course_id, user_id, role, joined_at, left_at) ON course_memberships TO grafana_ro;
GRANT SELECT (
  id, topic_id, user_id, status, outcome, goal_reached,
  started_at, completed_at, ended_at, ending_reason
) ON sessions TO grafana_ro;
GRANT SELECT (id, session_id, status, created_at, updated_at) ON report_attempts TO grafana_ro;
GRANT SELECT (id, topic_id, status, created_at, updated_at) ON summary_attempts TO grafana_ro;
