-- ══════════════════════════════════════════════════════════════
-- Snowflake Setup Template for API Data Ingestion
-- Run as ACCOUNTADMIN
-- Replace all {PLACEHOLDERS} with your values
-- ══════════════════════════════════════════════════════════════

USE ROLE ACCOUNTADMIN;

-- ── 1. Schema ────────────────────────────────────────────────
CREATE SCHEMA IF NOT EXISTS RAW.{PROVIDER_SCHEMA};


-- ── 2. Secret (JSON with credentials) ───────────────────────
-- For OAuth2 APIs:
CREATE OR REPLACE SECRET RAW.{SCHEMA}.{PROVIDER}_SECRET
  TYPE = GENERIC_STRING
  SECRET_STRING = '{"client_id":"YOUR_ID","secret":"YOUR_SECRET","refresh_token":"YOUR_TOKEN"}';

-- For API Key APIs:
-- SECRET_STRING = '{"api_key":"YOUR_API_KEY"}';

-- For SOAP APIs:
-- SECRET_STRING = '{"secret":"YOUR_SOAP_SECRET","port":8443}';


-- ── 3. Network Rule (whitelist API domain) ───────────────────
CREATE OR REPLACE NETWORK RULE RAW.{SCHEMA}.{PROVIDER}_NETWORK_RULE
  MODE       = EGRESS
  TYPE       = HOST_PORT
  VALUE_LIST = ('api.example.com:443');

-- For SOAP APIs using zeep, also add:
--   'schemas.xmlsoap.org:80', 'schemas.xmlsoap.org:443'
-- Example:
--   VALUE_LIST = ('soap.example.com:8443', 'schemas.xmlsoap.org:80', 'schemas.xmlsoap.org:443');


-- ── 4. External Access Integration ──────────────────────────
CREATE OR REPLACE EXTERNAL ACCESS INTEGRATION {PROVIDER}_ACCESS_INTEGRATION
  ALLOWED_NETWORK_RULES          = (RAW.{SCHEMA}.{PROVIDER}_NETWORK_RULE)
  ALLOWED_AUTHENTICATION_SECRETS = (RAW.{SCHEMA}.{PROVIDER}_SECRET)
  ENABLED = TRUE;

-- Multiple environments? Add all rules + secrets to ONE integration:
-- ALLOWED_NETWORK_RULES          = (RULE_ENV1, RULE_ENV2, RULE_ENV3)
-- ALLOWED_AUTHENTICATION_SECRETS = (SECRET_ENV1, SECRET_ENV2, SECRET_ENV3)


-- ── 5. Grant access ─────────────────────────────────────────
GRANT USAGE ON INTEGRATION {PROVIDER}_ACCESS_INTEGRATION TO ROLE DATA_ENGINEER;

-- For SOAP APIs using zeep (pulls from PyPI):
GRANT DATABASE ROLE SNOWFLAKE.PYPI_REPOSITORY_USER TO ROLE DATA_ENGINEER;

-- For prod role (if different from dev):
GRANT USAGE ON DATABASE RAW TO ROLE DATA_EXECUTE_DBT;
GRANT USAGE ON SCHEMA RAW.{SCHEMA} TO ROLE DATA_EXECUTE_DBT;
GRANT CREATE TABLE ON SCHEMA RAW.{SCHEMA} TO ROLE DATA_EXECUTE_DBT;
GRANT ALL ON ALL TABLES IN SCHEMA RAW.{SCHEMA} TO ROLE DATA_EXECUTE_DBT;
GRANT ALL ON FUTURE TABLES IN SCHEMA RAW.{SCHEMA} TO ROLE DATA_EXECUTE_DBT;


-- ── Verify ──────────────────────────────────────────────────
DESCRIBE INTEGRATION {PROVIDER}_ACCESS_INTEGRATION;
SHOW NETWORK RULES IN SCHEMA RAW.{SCHEMA};
SHOW SECRETS IN SCHEMA RAW.{SCHEMA};
