"""
dbt Python model: REST API with OAuth2 refresh token
Replaces: domo.write_dataframe(df, "MY_ORDERS")
"""
import json
import time
import pandas as pd
import requests
from datetime import datetime, timedelta


def _auth(creds):
    """Get access token via refresh_token grant."""
    resp = requests.post("https://api.example.com/oauth/token",
        data={
            "grant_type": "refresh_token",
            "client_id": creds["client_id"],
            "client_secret": creds["secret"],
            "refresh_token": creds["refresh_token"],
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


def _fetch_paginated(endpoint, data_key, from_date, to_date, headers,
                     extra_body=None, limit=10000):
    """Generic paginated POST fetcher with rate limit handling."""
    url = "https://api.example.com" + endpoint
    all_records, offset = [], 0
    while True:
        body = {
            "fromDate": from_date,
            "toDate": to_date,
            "offset": offset,
            "limit": limit,
        }
        if extra_body:
            body.update(extra_body)

        resp = requests.post(url, json=body, headers=headers, timeout=300)

        # Handle rate limiting
        if resp.status_code == 429:
            print("  Rate limit hit — waiting 120s")
            time.sleep(120)
            resp = requests.post(url, json=body, headers=headers, timeout=300)

        resp.raise_for_status()
        data = resp.json().get(data_key, [])
        if not data:
            break
        all_records.extend(data)
        print("  -> " + str(len(all_records)) + " records (offset=" + str(offset) + ")")
        if len(data) < limit:
            break
        offset += len(data)
    return all_records


def model(dbt, session):
    dbt.config(
        materialized="incremental",
        tags=["raw", "raw_myapi"],
        database="RAW",
        schema="MY_SCHEMA",
        unique_key=["ORDER_ID"],
        external_access_integrations=["MY_ACCESS_INTEGRATION"],
        secrets={"creds": "RAW.MY_SCHEMA.MY_SECRET"},
        packages=["requests", "pandas"],
    )

    import _snowflake
    creds = json.loads(_snowflake.get_generic_secret_string("creds"))
    token = _auth(creds)
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Authorization": "Bearer " + token,
    }

    # Date range
    to_date = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%dT23:59:59")
    from_date = "2024-01-01T00:00:01"

    # Incremental: only fetch new data
    if dbt.is_incremental:
        result = session.sql(
            "SELECT COALESCE(MAX(\"SALE_DATE\"), '2024-01-01') AS M FROM " + str(dbt.this)
        ).collect()
        from_date = str(result[0]["M"])[:19]
        print("Incremental from " + from_date)

    # Fetch
    print("Orders: " + from_date + " -> " + to_date)
    records = _fetch_paginated(
        "/api/v2/orders",
        "orders",
        from_date,
        to_date,
        headers,
    )

    if not records:
        return session.sql("SELECT NULL AS PLACEHOLDER WHERE 1=0")

    df = pd.DataFrame(records)
    df.columns = [c.upper() for c in df.columns]
    print("Orders: " + str(len(df)) + " rows")
    return session.create_dataframe(df)
