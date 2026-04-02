"""
dbt Python model: SOAP API with zeep client + syncMarker pagination
Replaces: domo.write_dataframe(df, "MY_RECEIPTS")

Requirements:
  - packages=["zeep"] needs PYPI_REPOSITORY_USER role granted
  - Network rule must include 'schemas.xmlsoap.org:80' and ':443'
  - Transport(session=Session()) — MUST use keyword arg, not positional
"""
import json
import pandas as pd
from datetime import date
from types import SimpleNamespace


def model(dbt, session):
    dbt.config(
        materialized="incremental",
        tags=["raw", "raw_mysoap"],
        database="RAW",
        schema="MY_SCHEMA",
        unique_key=["RECEIPT_ID", "LINE_ID"],
        external_access_integrations=["MY_ACCESS_INTEGRATION"],
        secrets={"creds": "RAW.MY_SCHEMA.MY_SECRET"},
        packages=["zeep", "requests", "pandas"],
    )

    import _snowflake
    from zeep import Client, Settings
    from zeep.transports import Transport
    from requests import Session

    creds = json.loads(_snowflake.get_generic_secret_string("creds"))
    BASE = "https://soap.example.com:8443"
    SVC  = BASE + "?ident=my-app&secret=" + creds["secret"]

    # Initialize zeep client
    # IMPORTANT: Transport(session=Session()) — keyword arg, not positional!
    # Positional assigns Session() to `cache`, not `session`
    client = Client(
        wsdl=BASE + "?wsdl",
        transport=Transport(session=Session()),
        settings=Settings(strict=False),
    )
    client.service._binding_options["address"] = SVC

    # Helper: build typed SOAP date
    def build_soap_date(dt):
        SoapDate = client.get_type("ns0:SoapDate")
        return SoapDate(day=dt.day, mon=dt.month, year=dt.year)

    fd = build_soap_date(date(2024, 1, 1))
    td = build_soap_date(date.today())

    # Incremental via syncMarker
    start_marker = 1
    if dbt.is_incremental:
        result = session.sql(
            "SELECT COALESCE(MAX(\"SYNCMARKER\"), 1) AS M FROM " + str(dbt.this)
        ).collect()
        start_marker = result[0]["M"]
        print("Incremental from syncMarker=" + str(start_marker))

    # Paginate using syncMarker
    all_items, marker = [], start_marker
    while True:
        print("  Fetching syncMarker=" + str(marker))
        batch = list(client.service.getReceipts({
            "fromDate": fd,
            "throughDate": td,
            "syncMarker": marker,
            "syncMarkerLimit": 1000,
        }) or [])
        if not batch:
            break
        bmax = max((getattr(r, "syncMarker", 0) for r in batch), default=0)
        if bmax <= marker and all_items:
            break
        all_items.extend(batch)
        marker = bmax + 1
        print("  -> " + str(len(all_items)) + " items, next=" + str(marker))

    # Parse into rows with UPPERCASE keys
    defaults = SimpleNamespace(quantity=0, price=0, totalAmount=0)
    rows = []
    for item in all_items:
        for line in getattr(item, "lineList", SimpleNamespace(line=[])).line:
            d = line.data or defaults
            if d.quantity == 0:
                continue
            fd_obj = item.financialDate
            rows.append({
                "RECEIPT_ID": getattr(item, "receiptId", None),
                "LINE_ID": getattr(line, "lineId", None),
                # NOTE: SOAP date objects may have .mon (custom) or .month (datetime.date)
                # Use str(fd_obj) if it's a datetime.date, or manual formatting if it's a SOAP type
                "FINANCIAL_DATE": (
                    str(fd_obj.year).zfill(4) + "-" +
                    str(fd_obj.mon).zfill(2) + "-" +
                    str(fd_obj.day).zfill(2)
                ) if fd_obj else None,
                "PRODUCT_NAME": getattr(line, "text", None),
                "QUANTITY": d.quantity,
                "TOTAL_AMOUNT": d.totalAmount / 100,
                "SYNCMARKER": getattr(item, "syncMarker", None),
            })

    print("Receipts: " + str(len(rows)) + " rows")
    if not rows:
        return session.sql("SELECT NULL AS PLACEHOLDER WHERE 1=0")
    return session.create_dataframe(pd.DataFrame(rows))


# ── GOTCHAS ──────────────────────────────────────────────────
#
# 1. Financial report endpoints (reportTurnoverBy...) may return
#    Python datetime.date objects instead of SOAP date types.
#    Use str(fd) which gives "2025-03-27" format.
#
# 2. Don't wrap SOAP body params in <request>...</request> —
#    zeep handles the envelope. Pass a plain dict.
#
# 3. If you get "500 Internal Server Error", log the response body:
#    if r.status_code != 200:
#        print("SOAP ERROR: " + r.text[:500])
#    This reveals the actual fault message from the server.
