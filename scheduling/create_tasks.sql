-- ══════════════════════════════════════════════════════════════
-- Snowflake Task Templates for dbt Model Scheduling
-- ══════════════════════════════════════════════════════════════

-- ── Daily ingestion task ─────────────────────────────────────
CREATE OR REPLACE TASK RAW.{SCHEMA}.TASK_{PROVIDER}_DAILY
  WAREHOUSE = COMPUTE_WH
  SCHEDULE  = 'USING CRON 0 5 * * * UTC'  -- 5 AM UTC daily
  COMMENT   = 'Daily API ingestion for {PROVIDER}'
AS
  EXECUTE DBT PROJECT "WORKSPACE_DB"."WORKSPACE_SCM"."WORKSPACE_NAME"
    project_root='/PROJECT_ROOT'
    args='run --target prod_ingestion --select tag:raw_{provider}';

-- Enable the task
ALTER TASK RAW.{SCHEMA}.TASK_{PROVIDER}_DAILY RESUME;


-- ── Useful commands ──────────────────────────────────────────

-- Run manually now
EXECUTE TASK RAW.{SCHEMA}.TASK_{PROVIDER}_DAILY;

-- Pause
ALTER TASK RAW.{SCHEMA}.TASK_{PROVIDER}_DAILY SUSPEND;

-- Change schedule (every 6 hours)
ALTER TASK RAW.{SCHEMA}.TASK_{PROVIDER}_DAILY SET
  SCHEDULE = 'USING CRON 0 */6 * * * UTC';

-- Check task status
DESCRIBE TASK RAW.{SCHEMA}.TASK_{PROVIDER}_DAILY;
SHOW TASKS IN SCHEMA RAW.{SCHEMA};

-- View run history
SELECT *
FROM TABLE(INFORMATION_SCHEMA.TASK_HISTORY())
ORDER BY SCHEDULED_TIME DESC
LIMIT 10;

-- Get dbt logs from a specific run (use query_id from task history)
SELECT SYSTEM$GET_DBT_LOG('your-query-id-here');

-- Check query history for dbt runs
SELECT QUERY_ID, EXECUTION_STATUS, START_TIME, END_TIME,
       DATEDIFF('minute', START_TIME, END_TIME) AS DURATION_MIN,
       ERROR_MESSAGE
FROM TABLE(INFORMATION_SCHEMA.QUERY_HISTORY())
WHERE QUERY_TEXT ILIKE '%raw_{provider}%'
ORDER BY START_TIME DESC
LIMIT 10;


-- ── Task DAG (if you need ordering) ─────────────────────────
-- Provider A runs first, then Provider B

CREATE OR REPLACE TASK RAW.SCHEMA.TASK_PROVIDER_A_DAILY
  WAREHOUSE = COMPUTE_WH
  SCHEDULE  = 'USING CRON 0 5 * * * UTC'
AS EXECUTE DBT PROJECT ... args='run --target prod --select tag:raw_provider_a';

CREATE OR REPLACE TASK RAW.SCHEMA.TASK_PROVIDER_B_DAILY
  WAREHOUSE = COMPUTE_WH
  AFTER RAW.SCHEMA.TASK_PROVIDER_A_DAILY
AS EXECUTE DBT PROJECT ... args='run --target prod --select tag:raw_provider_b';

-- Resume child first, then parent
ALTER TASK RAW.SCHEMA.TASK_PROVIDER_B_DAILY RESUME;
ALTER TASK RAW.SCHEMA.TASK_PROVIDER_A_DAILY RESUME;
