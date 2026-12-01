# Koinly import

Crypto tax history copied out of Koinly, to check our own tax figures against. `networth/koinly.py` owns the tables:

| Table | What it holds |
| --- | --- |
| `koinly_transactions` | Every non-ignored Koinly transaction: date, type/label, the from/to/fee sides (wallet, amount, currency, cost basis), the GBP `net_value` and the realised `gain` Koinly gives it. `raw` keeps the API record, with wallets reduced to their id. |
| `koinly_wallets` | The wallets and exchanges the transactions point at. |
| `koinly_tax_years` | Koinly's own summary per UK tax year (keyed by the year it starts in). An unlicensed portfolio only gets the recent years. |
| `koinly_settings` | The portfolio settings: GBP base currency, `shared_pool3` (UK share pooling), what counts as income. |

Load an export folder with `python -m networth koinly-import <folder>`. Each import replaces the previous one.

## Getting an export

Koinly charges for its own export, but the web app reads everything from `api.koinly.io` with the
`x-auth-token` and `x-portfolio-token` headers. Cloudflare only lets those requests through from the signed-in
browser, so they're made from a logged-in `app.koinly.io` tab and each response saved as-is:

- `txns_pNNN.json`: `GET /api/transactions?per_page=100&page=N&order=net_value&q[m]=and&q[ignored_false]=1` (100 is the largest page it accepts)
- `wallets.json`: `GET /api/wallets?per_page=100`
- `portfolios.json`: `GET /api/portfolios`
- `stats_tax.json`: `{year: GET /api/stats/tax?year=<year>}` for each year

The 2026-12-01 export (Koinly last synced 2025-07-17; 2,832 transactions from 2017-09 to 2025-07) is in
`~/data/networth/koinly-export-20261201`.
