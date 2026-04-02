# Domo → Snowflake Migration Guide

Migrate API data ingestion pipelines from **Domo Jupyter notebooks** to **Snowflake dbt Python models**. 

Battle-tested with 30+ pipelines across SOAP and REST APIs.

## Why migrate?

| Domo Notebooks | Snowflake dbt Python Models |
|---|---|
| Fragile scheduling, random 404s on empty datasets | Native Snowflake Tasks, rock-solid scheduling |
| Credentials in `.env` files | Snowflake Secrets (encrypted, role-based access) |
| Full refresh every run | Incremental MERGE — only fetch new data |
| No version control | Git-backed Workspaces |
| Separate platform from your data warehouse | Everything in one place |

## Architecture

```
Domo Notebook                          Snowflake dbt Python Model
┌──────────────────────┐               ┌──────────────────────────────┐
│ import domojupyter   │               │ def model(dbt, session):     │
│ from dotenv import   │     →         │   dbt.config(...)            │
│ load_dotenv()        │               │   import _snowflake          │
│ secret = os.getenv() │               │   creds = get_secret()       │
│ ...fetch API...      │               │   ...fetch API...            │
│ domo.write_dataframe │               │   return session.create_df   │
└──────────────────────┘               └──────────────────────────────┘
     ↓ writes to                            ↓ writes to
  Domo Dataset                         Snowflake Table (RAW schema)
```

## Quick start

### 1. Set up Snowflake infrastructure

```sql
-- Run as ACCOUNTADMIN (see setup/01_snowflake_setup.sql for full script)
CREATE SECRET RAW.MY_SCHEMA.MY_SECRET
  TYPE = GENERIC_STRING
  SECRET_STRING = '{"api_key":"your-key-here"}';

CREATE NETWORK RULE RAW.MY_SCHEMA.MY_NETWORK_RULE
  MODE = EGRESS TYPE = HOST_PORT
  VALUE_LIST = ('api.example.com:443');

CREATE EXTERNAL ACCESS INTEGRATION MY_ACCESS_INTEGRATION
  ALLOWED_NETWORK_RULES = (RAW.MY_SCHEMA.MY_NETWORK_RULE)
  ALLOWED_AUTHENTICATION_SECRETS = (RAW.MY_SCHEMA.MY_SECRET)
  ENABLED = TRUE;
```

### 2. Add the schema macro

Copy [`macros/generate_schema_name.sql`](macros/generate_schema_name.sql) to your dbt project. Without this, dbt prepends the target schema to your custom schema.

### 3. Create a dbt Python model

Each `domo.write_dataframe(df, "DATASET")` becomes one `.py` file. See [`examples/`](examples/) for templates covering REST and SOAP APIs.

### 4. Test

```sql
EXECUTE DBT PROJECT FROM WORKSPACE "your_workspace"
  project_root='/your_project'
  args='run --target dev_ingestion --select your_model_name';
```

### 5. Schedule

```sql
CREATE TASK RAW.MY_SCHEMA.TASK_DAILY
  WAREHOUSE = COMPUTE_WH
  SCHEDULE = 'USING CRON 0 5 * * * UTC'
AS EXECUTE DBT PROJECT ... args='run --target prod --select tag:raw_provider';
```

## Repo structure

```
├── README.md                          ← you are here
├── GUIDE.md                           ← full step-by-step migration guide
├── setup/
│   └── 01_snowflake_setup.sql         ← template for secrets, network rules, integrations
├── macros/
│   ├── generate_schema_name.sql       ← required for custom schemas
│   └── migrate_historical.sql         ← one-time MERGE from Domo tables
├── examples/
│   ├── rest-oauth/
│   │   └── RAW_EXAMPLE_ORDERS.py      ← REST API with OAuth2 refresh token
│   ├── rest-apikey/
│   │   └── RAW_EXAMPLE_RECORDS.py     ← REST API with API key + pagination
│   └── soap-zeep/
│       └── RAW_EXAMPLE_RECEIPTS.py    ← SOAP API with zeep client
├── scheduling/
│   └── create_tasks.sql               ← Snowflake Task templates
└── ERRORS.md                          ← every error we hit and how to fix it
```

## Auth pattern mapping

| Domo | Snowflake |
|---|---|
| `os.getenv("secret")` | `_snowflake.get_generic_secret_string("alias")` |
| `domo.read_dataframe("dataset")` | `session.sql("SELECT ... FROM " + str(dbt.this))` |
| `domo.write_dataframe(df, "name")` | `return session.create_dataframe(df)` |
| `pip install package` | `packages=["package"]` in `dbt.config()` |
| Domo scheduled DataFlow | Snowflake Task + `EXECUTE DBT PROJECT` |

## Key decisions

### When to use `incremental` vs `table`

| Data type | Materialization | Why |
|---|---|---|
| Transactional (orders, events, receipts) | `incremental` | Only fetch new rows each run |
| Reference (products, categories, templates) | `table` | Small dataset, full replace is fine |
| Reports / summaries | `table` | Aggregated data, full replace with date filter |

### Code sharing across models

dbt macros are Jinja (SQL only) — you can't use them in Python models. Options:

| Approach | When to use |
|---|---|
| Inline helpers in each model | Early stage, < 10 models |
| Snowflake stage import | 10+ models, CI/CD in place |

## Contributing

Found an edge case? Hit an error not covered here? PRs welcome.

## License

MIT
