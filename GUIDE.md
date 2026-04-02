# Full Migration Guide

## Step 1: Analyze the Domo notebook

Read the `.ipynb` and build this inventory:

| What to find | Where to look | Maps to |
|---|---|---|
| API credentials | `os.getenv("secret")`, `load_dotenv()` | Snowflake SECRET (GENERIC_STRING) |
| API base URL + port | `BASE_URL = "https://..."` | NETWORK RULE (EGRESS, HOST_PORT) |
| Each `domo.write_dataframe(df, "NAME")` | End of each section | One dbt Python model |
| Auth method | OAuth2, API key, SOAP | Secret JSON structure |
| Pagination pattern | offset/limit, syncMarker, pageIndex | Pagination loop in model |
| Rate limiting | `time.sleep()`, 429 handling | Carry over as-is |

**Rule of thumb:** one `domo.write_dataframe()` = one dbt model file.

---

## Step 2: Create Snowflake infrastructure

See [`setup/01_snowflake_setup.sql`](setup/01_snowflake_setup.sql) for the full template. Run as `ACCOUNTADMIN`.

Four objects per provider:
1. **SECRET** — stores API credentials as JSON
2. **NETWORK RULE** — whitelists the API domain:port for egress
3. **EXTERNAL ACCESS INTEGRATION** — links rules + secrets together
4. **GRANT** — gives your role access to the integration

**Multiple environments for one provider?** One integration, multiple rules and secrets:
```sql
CREATE EXTERNAL ACCESS INTEGRATION MY_INTEGRATION
  ALLOWED_NETWORK_RULES = (RULE_ENV1, RULE_ENV2, RULE_ENV3)
  ALLOWED_AUTHENTICATION_SECRETS = (SECRET_ENV1, SECRET_ENV2, SECRET_ENV3)
  ENABLED = TRUE;
```

**SOAP APIs (zeep):** Two extra requirements:
- Add `schemas.xmlsoap.org:80` and `schemas.xmlsoap.org:443` to the network rule (zeep fetches XSD schemas)
- Grant PyPI access: `GRANT DATABASE ROLE SNOWFLAKE.PYPI_REPOSITORY_USER TO ROLE DATA_ENGINEER`

---

## Step 3: Add the schema macro

Without [`macros/generate_schema_name.sql`](macros/generate_schema_name.sql), dbt prepends the target schema to your custom schema. If your target schema is `DEFAULT` and your model says `schema="SALES"`, you get `DEFAULT_SALES` instead of `SALES`.

The macro is 5 lines. Add it once, forget about it.

---

## Step 4: Create dbt Python models

See [`examples/`](examples/) for complete templates covering:
- REST API with OAuth2 (`rest-oauth/`)
- REST API with API key + pagination (`rest-apikey/`)
- SOAP API with zeep (`soap-zeep/`)

### Model anatomy

Every model follows this pattern:

```python
def model(dbt, session):
    # 1. Config
    dbt.config(materialized="incremental", database="RAW", schema="MY_SCHEMA", ...)
    
    # 2. Auth
    import _snowflake
    creds = json.loads(_snowflake.get_generic_secret_string("creds"))
    
    # 3. Incremental window (skip on first run)
    if dbt.is_incremental:
        last_date = session.sql("SELECT MAX(...) FROM " + str(dbt.this)).collect()
    
    # 4. Fetch data (with pagination)
    all_records = paginate(...)
    
    # 5. Parse + return
    df = pd.DataFrame(all_records)
    df.columns = [c.upper() for c in df.columns]  # CRITICAL
    return session.create_dataframe(df)
```

### Materialization cheat sheet

| Data type | `materialized` | `unique_key` |
|---|---|---|
| Transactional (orders, events) | `incremental` | Composite: `["ORDER_ID", "LINE_ID"]` |
| Reference (products, categories) | `table` | Not needed |
| Reports / summaries | `table` | Not needed |

---

## Step 5: Migrate historical data

Your Domo datasets have historical data you don't want to re-fetch from the API. Use a MERGE macro to safely insert it.

See [`macros/migrate_historical.sql`](macros/migrate_historical.sql) for the template.

Key points:
- Domo tables have extra columns (`ROWID_DOMO_INTERNAL`, `DATAID_DOMO_INTERNAL`, `RECORDED_DOMO_INTERNAL`) — skip them
- Domo columns are lowercase, Snowflake needs uppercase — alias in the SELECT
- `WHEN NOT MATCHED THEN INSERT` — safe to run multiple times

Run once:
```sql
EXECUTE DBT PROJECT ... args='run-operation migrate_historical';
```

---

## Step 6: Validate

Before decommissioning the Domo notebook:

```sql
-- Compare row counts
SELECT 'DOMO' AS source, COUNT(*) FROM DOMO.SCHEMA.DATASET
UNION ALL
SELECT 'RAW' AS source, COUNT(*) FROM RAW.SCHEMA.TABLE;

-- Compare date ranges
SELECT MIN(DATE_COL), MAX(DATE_COL) FROM RAW.SCHEMA.TABLE;

-- Spot-check a few rows
SELECT * FROM RAW.SCHEMA.TABLE WHERE DATE_COL = '2025-01-15' LIMIT 10;
```

---

## Step 7: Schedule

See [`scheduling/create_tasks.sql`](scheduling/create_tasks.sql).

Use tags to run providers independently:
```sql
-- All models for one provider
args='run --target prod --select tag:raw_provider_a'

-- Everything
args='run --target prod --select tag:raw_provider_a tag:raw_provider_b'
```

---

## Naming conventions

| Object | Pattern | Example |
|---|---|---|
| Schema | `RAW.{PROVIDER}` | `RAW.SALES_API` |
| Secret | `{PROVIDER}_{ENV}_SECRET` | `SALES_PROD_SECRET` |
| Network rule | `{PROVIDER}_{ENV}_NETWORK_RULE` | `SALES_PROD_NETWORK_RULE` |
| Integration | `{PROVIDER}_ACCESS_INTEGRATION` | `SALES_ACCESS_INTEGRATION` |
| dbt model | `RAW_{PROVIDER}_{ENV}_{DATASET}` | `RAW_SALES_PROD_ORDERS` |
| Tag | `raw_{provider}` | `raw_sales` |
| Task | `TASK_{PROVIDER}_DAILY` | `TASK_SALES_DAILY` |

---

## profiles.yml

```yaml
outputs:
  dev:
    type: snowflake
    role: DATA_ENGINEER
    warehouse: COMPUTE_WH
    database: DEV_DB
    schema: DEV_SCHEMA

  dev_ingestion:
    type: snowflake
    role: DATA_INGESTION
    warehouse: COMPUTE_API
    database: RAW
    schema: DEFAULT_SCHEMA

  prod_ingestion:
    type: snowflake
    role: DATA_EXECUTE_DBT
    warehouse: COMPUTE_API
    database: RAW
    schema: DEFAULT_SCHEMA
```

Use `dev_ingestion` for testing, `prod_ingestion` for scheduled tasks. The `generate_schema_name` macro ensures each model writes to its own schema regardless of the target default.

---

## Checklist

- [ ] Read Domo notebook, list all endpoints + datasets
- [ ] Create SECRET (GENERIC_STRING with JSON credentials)
- [ ] Create NETWORK RULE (domain:port + xmlsoap.org if SOAP)
- [ ] Create/update EXTERNAL ACCESS INTEGRATION
- [ ] GRANT USAGE to your role (+ PYPI_REPOSITORY_USER if zeep)
- [ ] Add `generate_schema_name` macro
- [ ] Create one `.py` model per dataset
- [ ] Test smallest dataset first (lookups, reference tables)
- [ ] Test incremental works (run twice, verify no dupes)
- [ ] Migrate historical data with MERGE macro
- [ ] Validate row counts + date ranges vs Domo
- [ ] Create Snowflake Task for scheduling
- [ ] Grant prod role privileges on target schemas
- [ ] Decommission Domo notebook
