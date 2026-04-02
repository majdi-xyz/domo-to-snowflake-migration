-- Required for dbt Python models that specify database="RAW", schema="CUSTOM"
-- Without this macro, dbt prepends the target schema:
--   schema="CUSTOM" → writes to "TARGET_SCHEMA_CUSTOM" (wrong)
-- With this macro:
--   schema="CUSTOM" → writes to "CUSTOM" (correct)

{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is not none -%}
        {{ custom_schema_name | trim }}
    {%- else -%}
        {{ target.schema }}
    {%- endif -%}
{%- endmacro %}
