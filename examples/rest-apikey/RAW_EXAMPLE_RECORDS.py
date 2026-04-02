"""
dbt Python model: REST API with API key + pageIndex/pageSize pagination
Replaces: domo.write_dataframe(df, "MY_RECORDS")
"""
import json
import time
import pandas as pd
import requests
from datetime import datetime, timedelta


def _fetch_all(base_url, headers, endpoint, params=None, page_size=100):
    """Fetch all pages using pageIndex/pageSize + hasMoreData flag."""
    if params is None:
        params = {}
    params["pageSize"] = page_size
    all_records, page = [], 0
    while True:
        params["pageIndex"] = page
        resp = requests.get(base_url + endpoint, headers=headers, params=params, timeout=60)
        if resp.status_code == 429:
            time.sleep(2 ** min(page, 5))
            continue
        resp.raise_for_status()
        data = resp.json()
        payload = data.get("payload", [])
        all_records.extend(payload)
        print("  -> " + str(len(all_records)) + " records (page " + str(page) + ")")
        if not data.get("hasMoreData", False):
            break
        page += 1
    return all_records


def _safe_get(d, *keys, default=None):
    """Safely traverse nested dicts."""
    for k in keys:
        if not isinstance(d, dict):
            return default
        d = d.get(k)
        if d is None:
            return default
    return d


def model(dbt, session):
    dbt.config(
        materialized="table",
        tags=["raw", "raw_myapi"],
        database="RAW",
        schema="MY_SCHEMA",
        external_access_integrations=["MY_ACCESS_INTEGRATION"],
        secrets={"creds": "RAW.MY_SCHEMA.MY_SECRET"},
        packages=["requests", "pandas"],
    )

    import _snowflake
    creds = json.loads(_snowflake.get_generic_secret_string("creds"))
    BASE = "https://api.example.com"
    HEADERS = {"X-API-Key": creds["api_key"], "Accept": "application/json"}

    # Fetch all records
    raw = _fetch_all(BASE, HEADERS, "/api/records")
    print("Fetched " + str(len(raw)) + " records")

    # Parse — flatten nested JSON into flat rows with UPPERCASE keys
    rows = []
    for r in raw:
        if not isinstance(r, dict):
            continue
        rows.append({
            "RECORD_ID": _safe_get(r, "id"),
            "TITLE": _safe_get(r, "title", default=""),
            "STATUS_ID": _safe_get(r, "status", "id"),
            "STATUS_TITLE": _safe_get(r, "status", "title", default=""),
            "AMOUNT": _safe_get(r, "amount", "value", default=0.0),
            "CURRENCY": _safe_get(r, "amount", "currencySymbol"),
            "CONTACT_NAME": _safe_get(r, "contact", "name", default=""),
            "CREATED_ON": _safe_get(r, "createdOn"),
            "LAST_CHANGED_ON": _safe_get(r, "lastChangedOn"),
        })

    if not rows:
        return session.sql("SELECT NULL AS PLACEHOLDER WHERE 1=0")

    return session.create_dataframe(pd.DataFrame(rows))


# ── Variant: incremental with date chunking ──────────────────
# If the API times out on large date ranges, chunk by month:
#
# from dateutil.relativedelta import relativedelta
#
# current = start_date
# while current <= end_date:
#     chunk_end = min(current + relativedelta(months=1) - timedelta(days=1), end_date)
#     records = _fetch_all(BASE, HEADERS, "/api/records",
#         params={"fromDate": current.strftime("%Y-%m-%d"), "toDate": chunk_end.strftime("%Y-%m-%d")})
#     all_records.extend(records)
#     current = chunk_end + timedelta(days=1)
