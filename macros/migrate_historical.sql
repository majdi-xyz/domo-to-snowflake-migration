-- One-time migration of historical data from Domo to Snowflake
-- Run with: dbt run-operation migrate_historical
--
-- Domo tables have 3 internal columns to skip:
--   ROWID_DOMO_INTERNAL, DATAID_DOMO_INTERNAL, RECORDED_DOMO_INTERNAL
--
-- Domo columns are lowercase → alias to UPPERCASE for Snowflake
-- Uses WHEN NOT MATCHED → safe to run multiple times (no duplicates)

{% macro migrate_historical() %}

{% set migrations = [
    {
        "source": "DOMO.MY_SCHEMA.MY_DOMO_DATASET",
        "target": "RAW.MY_SCHEMA.RAW_MY_TABLE",
        "key_cols": ["ORDER_ID", "LINE_ID"],
        "col_map": {
            "order_id": "ORDER_ID",
            "line_id": "LINE_ID",
            "product_name": "PRODUCT_NAME",
            "quantity": "QUANTITY",
            "total_amount": "TOTAL_AMOUNT",
            "sale_date": "SALE_DATE",
        },
    },
    -- Add more migrations here
] %}

{% for m in migrations %}

MERGE INTO {{ m.target }} AS tgt
USING (
    SELECT
        {% for src_col, tgt_col in m.col_map.items() %}
        "{{ src_col }}" AS {{ tgt_col }}{% if not loop.last %},{% endif %}
        {% endfor %}
    FROM {{ m.source }}
) AS src
ON {% for key in m.key_cols %}tgt.{{ key }} = src.{{ key }}{% if not loop.last %} AND {% endif %}{% endfor %}
WHEN NOT MATCHED THEN INSERT (
    {% for tgt_col in m.col_map.values() %}{{ tgt_col }}{% if not loop.last %}, {% endif %}{% endfor %}
) VALUES (
    {% for tgt_col in m.col_map.values() %}src.{{ tgt_col }}{% if not loop.last %}, {% endif %}{% endfor %}
);

{% endfor %}

{% endmacro %}
