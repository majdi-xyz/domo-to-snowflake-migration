# Error Guide

Every error encountered during migration, with the fix. Sorted by frequency.

---

## `"No jinja in python model code is allowed"`

**Cause:** dbt parser found `{{` or `}}` in your `.py` file.

**Fix:** Use string concatenation instead of f-strings with braces.
```python
# BAD
body = f"<tag>{{value}}</tag>"

# GOOD
body = "<tag>" + str(value) + "</tag>"
```

---

## `invalid identifier 'my_column'`

**Cause:** Your DataFrame has lowercase column names, but Snowflake's incremental MERGE references them uppercase.

**Fix:** Uppercase all columns before returning.
```python
df.columns = [c.upper() for c in df.columns]
```

---

## `Insufficient privileges to operate on schema 'X'`

**Cause:** The role in your `profiles.yml` target doesn't have write access to the target schema.

**Fix:** Grant privileges (run as ACCOUNTADMIN):
```sql
GRANT USAGE ON DATABASE RAW TO ROLE YOUR_ROLE;
GRANT USAGE ON SCHEMA RAW.YOUR_SCHEMA TO ROLE YOUR_ROLE;
GRANT CREATE TABLE ON SCHEMA RAW.YOUR_SCHEMA TO ROLE YOUR_ROLE;
GRANT ALL ON ALL TABLES IN SCHEMA RAW.YOUR_SCHEMA TO ROLE YOUR_ROLE;
GRANT ALL ON FUTURE TABLES IN SCHEMA RAW.YOUR_SCHEMA TO ROLE YOUR_ROLE;
```

---

## `model function should return only one dataframe`

**Cause:** Your model writes to multiple tables using `session.write_pandas()` instead of returning a single DataFrame.

**Fix:** One model = one DataFrame. Split into separate model files, each returning one DataFrame.

---

## `Duplicate row detected during DML action`

**Cause:** Your `unique_key` isn't actually unique. Common with line-level data where a parent ID has multiple child rows.

**Fix:** Use a composite unique key:
```python
dbt.config(unique_key=["PARENT_ID", "LINE_ID"], ...)
```

---

## `ReadTimeout` / `504 Gateway Timeout`

**Cause:** Too much data in a single API request.

**Fix:** Chunk by month:
```python
from dateutil.relativedelta import relativedelta
current = start_date
while current <= end_date:
    chunk_end = min(current + relativedelta(months=1) - timedelta(days=1), end_date)
    records = fetch(current, chunk_end)
    all_records.extend(records)
    current = chunk_end + timedelta(days=1)
```

Also bump `timeout=300` on the request.

---

## `Device or resource busy` (zeep / SOAP)

**Cause:** `schemas.xmlsoap.org` is not in your network rule. Zeep tries to fetch XSD schemas during WSDL parsing.

**Fix:** Add to your network rule:
```sql
ALTER NETWORK RULE ... SET VALUE_LIST = ('api.example.com:443', 'schemas.xmlsoap.org:80', 'schemas.xmlsoap.org:443');
```

---

## `SOAP 500 Internal Server Error`

**Cause:** The SOAP server rejected your XML request. Usually wrong parameter structure.

**Fix:** 
1. Add error logging to see the actual fault message:
```python
if r.status_code != 200:
    print("SOAP ERROR: " + r.text[:500])
    raise Exception("SOAP " + str(r.status_code) + ": " + r.text[:500])
```
2. If using zeep, don't wrap params in `<request>` — zeep handles the envelope. Pass a plain dict.
3. If using raw XML, check the WSDL for the expected parameter structure.

---

## `'datetime.date' object has no attribute 'mon'`

**Cause:** Some SOAP endpoints return Python `datetime.date` objects instead of custom SOAP date types. `datetime.date` uses `.month`, not `.mon`.

**Fix:** Use `str(fd)` which works for both:
```python
# BAD — breaks on datetime.date
"DATE": str(fd.year) + "-" + str(fd.mon) + "-" + str(fd.day)

# GOOD — works for both types
"DATE": str(fd) if fd else None
```

---

## Schema writes to `TARGET_CUSTOM` instead of `CUSTOM`

**Cause:** dbt's default `generate_schema_name` macro prepends the target schema.

**Fix:** Add `macros/generate_schema_name.sql`:
```sql
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is not none -%}
        {{ custom_schema_name | trim }}
    {%- else -%}
        {{ target.schema }}
    {%- endif -%}
{%- endmacro %}
```

---

## `leading zeros in decimal integer literals are not permitted`

**Cause:** Python 3 doesn't allow `03` as an integer literal.

**Fix:**
```python
# BAD
date(2025, 03, 1)

# GOOD
date(2025, 3, 1)
```

---

## `invalid identifier 'COLUMN'` on incremental (after column changes)

**Cause:** The existing table has a different schema than what your model now produces. dbt's MERGE references columns that don't exist.

**Fix:** Drop the table and full-refresh:
```sql
DROP TABLE IF EXISTS RAW.SCHEMA.TABLE_NAME;
```
```sql
EXECUTE DBT PROJECT ... args='run --target dev --select MODEL_NAME --full-refresh';
```

---

## `Transport(session=Session())` assigns to wrong parameter

**Cause:** In zeep, `Transport(Session())` positionally assigns `Session()` to `cache`, not `session`.

**Fix:** Use keyword argument:
```python
# BAD
Transport(Session())

# GOOD
Transport(session=Session())
```

---

## Empty DataFrame errors

**Cause:** `session.create_dataframe()` on an empty pandas DataFrame throws cryptic errors.

**Fix:** Guard with an empty SQL result:
```python
if not rows:
    return session.sql("SELECT NULL AS PLACEHOLDER WHERE 1=0")
return session.create_dataframe(pd.DataFrame(rows))
```

---

## `Statement not found` when checking logs

**Cause:** You killed the query before it completed. Snowflake only generates logs on completion.

**Fix:** Let the run complete, then check:
```sql
SELECT SYSTEM$GET_DBT_LOG('query-id-here');
```

Or check query history in Snowsight: **Activity → Query History** → filter by time and status.

---

## `pip install` doesn't work in dbt Python models

**Cause:** dbt Python models don't have a shell. You can't run pip.

**Fix:** Use `packages=[]` in `dbt.config()`:
```python
dbt.config(packages=["requests", "pandas", "zeep"])
```

Packages must be available in Snowflake's Anaconda channel or PyPI (requires `PYPI_REPOSITORY_USER` role).

---

## Rate limit (429) crashes the pipeline

**Cause:** API rate limiting without retry logic.

**Fix:** Add retry with backoff:
```python
resp = requests.post(url, json=body, headers=headers, timeout=300)
if resp.status_code == 429:
    wait = int(resp.headers.get("Retry-After", 120))
    print("Rate limited — waiting " + str(wait) + "s")
    time.sleep(wait)
    resp = requests.post(url, json=body, headers=headers, timeout=300)
resp.raise_for_status()
```
