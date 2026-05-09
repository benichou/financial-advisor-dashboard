# Advisor: {{ advisor_name }}

## Summary

- **Total AUM:** {{ total_aum }}
- **Account count:** {{ account_count }}

## Custodian distribution

{% if custodians -%}
| Custodian | AUM | Accounts |
|---|---|---|
{% for c in custodians -%}
| {{ c.name }} | {{ c.aum_at_custodian }} | {{ c.account_count }} |
{% endfor %}
{%- else -%}
_(no custodian relationships)_
{%- endif %}

## Top holdings (across all accounts under this advisor)

{% if top_holdings -%}
| Ticker | Security | Market value | Accounts holding |
|---|---|---|---|
{% for h in top_holdings -%}
| {{ h.ticker }} | {{ h.name or "_(unknown)_" }} | {{ h.market_value }} | {{ h.accounts_holding }} |
{% endfor %}
{%- else -%}
_(no holdings)_
{%- endif %}
