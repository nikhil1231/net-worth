"""
Crypto tax history imported from a Koinly export (see docs/koinly.md): its wallets, every non-ignored
transaction with Koinly's GBP valuation and realised gain, and the per-tax-year summaries it computed.
Kept apart from the spending `transactions` table: this is the record to check our own tax figures against.

An export is a folder of the API's own JSON responses: txns_p*.json (pages of /api/transactions),
wallets.json, portfolios.json and stats_tax.json ({year: /api/stats/tax?year=...}).
"""
import json
from decimal import Decimal
from pathlib import Path

SCHEMA = '''
CREATE TABLE IF NOT EXISTS koinly_wallets (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, wallet_type TEXT, service TEXT, address TEXT,
  txn_count BIGINT, synced_at TEXT, raw JSONB NOT NULL
);
-- One Koinly transaction. A side (from/to/fee) is NULL when the transaction doesn't have it: a deposit has
-- only `to`, a withdrawal only `from`, a trade both. Values are GBP (the portfolio's base currency).
CREATE TABLE IF NOT EXISTS koinly_transactions (
  id TEXT PRIMARY KEY,
  date TEXT NOT NULL,                       -- ISO 8601 UTC
  type TEXT NOT NULL,                       -- buy, sell, exchange, transfer, crypto_deposit, ...
  label TEXT,                               -- reward, lending_interest, cost, airdrop, liquidity_in, ...
  from_wallet TEXT, from_amount NUMERIC, from_currency TEXT, from_currency_id BIGINT, from_cost_basis NUMERIC,
  to_wallet TEXT, to_amount NUMERIC, to_currency TEXT, to_currency_id BIGINT, to_cost_basis NUMERIC,
  fee_wallet TEXT, fee_amount NUMERIC, fee_currency TEXT, fee_currency_id BIGINT,
  net_value NUMERIC,                        -- GBP value of the transaction at the time
  fee_value NUMERIC,
  gain NUMERIC,                             -- realised gain Koinly attributes to it
  net_value_source TEXT,
  missing_rates BIGINT NOT NULL DEFAULT 0,
  missing_cost_basis BIGINT NOT NULL DEFAULT 0,
  manual BIGINT NOT NULL DEFAULT 0,
  description TEXT, txhash TEXT, method_name TEXT, cost_basis_method TEXT,
  raw JSONB NOT NULL,                       -- the API record, with wallets reduced to their id
  imported_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS koinly_transactions_date ON koinly_transactions(date);
-- Koinly's own summary for a UK tax year (6 April to 5 April), keyed by the year it starts in.
CREATE TABLE IF NOT EXISTS koinly_tax_years (
  year BIGINT PRIMARY KEY, start_date TEXT, end_date TEXT,
  capital_gains_net NUMERIC, capital_gains_proceeds NUMERIC, capital_gains_costs NUMERIC,
  disposals BIGINT, income_total NUMERIC, expenses_total NUMERIC,
  results JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS koinly_settings (id BIGINT PRIMARY KEY CHECK(id=1), portfolio JSONB NOT NULL, imported_at TEXT NOT NULL);
'''


def initialise(store):
  from networth.store import create
  create(store.conn, SCHEMA)


def _decimal(value):
  return None if value is None else Decimal(value)


def _slim_currency(currency):
  if not currency:
    return currency
  return {k: currency.get(k) for k in ('id', 'symbol', 'name', 'type', 'fiat', 'nft', 'token_address')}


def _slim(txn):
  """The API repeats each wallet's full record (and every currency's icon) on every side: keep ids only."""
  txn = dict(txn)
  for side in ('from', 'to', 'fee'):
    if txn.get(side):
      part = dict(txn[side])
      part['wallet'] = (part.get('wallet') or {}).get('id')
      part['currency'] = _slim_currency(part.get('currency'))
      txn[side] = part
  return txn


def _side(txn, side):
  part = txn.get(side) or {}
  currency = part.get('currency') or {}
  wallet = part.get('wallet') or {}
  return {
    f'{side}_wallet': wallet.get('id') if isinstance(wallet, dict) else wallet,
    f'{side}_amount': _decimal(part.get('amount')),
    f'{side}_currency': currency.get('symbol'),
    f'{side}_currency_id': currency.get('id'),
    **({f'{side}_cost_basis': _decimal(part.get('cost_basis'))} if side != 'fee' else {}),
  }


def transaction_row(txn, imported_at):
  return {
    'id': txn['id'], 'date': txn['date'], 'type': txn['type'], 'label': txn.get('label'),
    **_side(txn, 'from'), **_side(txn, 'to'), **_side(txn, 'fee'),
    'net_value': _decimal(txn.get('net_value')), 'fee_value': _decimal(txn.get('fee_value')),
    'gain': _decimal(txn.get('gain')), 'net_value_source': txn.get('net_value_source'),
    'missing_rates': bool(txn.get('missing_rates')), 'missing_cost_basis': bool(txn.get('missing_cost_basis')),
    'manual': bool(txn.get('manual')), 'description': txn.get('description'), 'txhash': txn.get('txhash'),
    'method_name': txn.get('method_name'), 'cost_basis_method': txn.get('cost_basis_method'),
    'raw': json.dumps(_slim(txn)), 'imported_at': imported_at,
  }


def import_export(store, folder):
  """Load an export folder into the koinly_* tables, replacing what an earlier import put there."""
  from networth.store import now
  folder = Path(folder)
  imported_at = now()
  txns = {}
  for page in sorted(folder.glob('txns_p*.json')):
    for txn in json.loads(page.read_text())['transactions']:
      txns[txn['id']] = txn
  wallets = json.loads((folder / 'wallets.json').read_text())['wallets']
  portfolio = json.loads((folder / 'portfolios.json').read_text())['portfolios'][0]
  years = json.loads((folder / 'stats_tax.json').read_text()) if (folder / 'stats_tax.json').exists() else {}
  columns = list(transaction_row(next(iter(txns.values())), imported_at)) if txns else []
  with store.conn:
    for table in ('koinly_transactions', 'koinly_wallets', 'koinly_tax_years', 'koinly_settings'):
      store.conn.execute(f'DELETE FROM {table}')
    store.conn.executemany(
      f'INSERT INTO koinly_transactions ({",".join(columns)}) VALUES ({",".join(f"%({c})s" for c in columns)})',
      [transaction_row(t, imported_at) for t in txns.values()])
    store.conn.executemany(
      '''INSERT INTO koinly_wallets (id,name,wallet_type,service,address,txn_count,synced_at,raw)
         VALUES (%s,%s,%s,%s,%s,%s,%s,%s)''',
      [(w['id'], w['name'], w.get('wallet_type'), (w.get('wallet_service') or {}).get('name'), w.get('display_address'),
        w.get('txn_count'), w.get('synced_at'), json.dumps(w)) for w in wallets])
    for year, stats in years.items():
      results = (stats or {}).get('results')
      if not results:
        continue  # Koinly hadn't computed this year (unlicensed portfolios only get the recent ones)
      gains, income, expenses = results.get('capital_gains', {}), results.get('income', {}), results.get('expenses', {})
      store.conn.execute(
        '''INSERT INTO koinly_tax_years (year,start_date,end_date,capital_gains_net,capital_gains_proceeds,
           capital_gains_costs,disposals,income_total,expenses_total,results) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
        (int(year), results.get('from'), results.get('to'), _decimal(gains.get('net')), _decimal(gains.get('proceeds')),
         _decimal(gains.get('costs')), gains.get('disposals'), _decimal(income.get('total')),
         _decimal(expenses.get('total')), json.dumps(results)))
    store.conn.execute('INSERT INTO koinly_settings (id, portfolio, imported_at) VALUES (1, %s, %s)',
                       (json.dumps(portfolio), imported_at))
  return {'transactions': len(txns), 'wallets': len(wallets),
          'tax_years': sum(1 for s in years.values() if (s or {}).get('results'))}


INCOME_LABELS = ('reward', 'lending_interest', 'airdrop', 'other_income')


def tax_year(date):
  """The UK tax year (6 April to 5 April) a date falls in, named by the year it starts."""
  year = int(date[:4])
  return year if date[5:10] >= '04-06' else year - 1


def overview(store):
  """Everything the Koinly page shows: transactions with wallet names, and per-tax-year totals beside Koinly's own."""
  wallets = {r['id']: r['name'] for r in store.conn.execute('SELECT id, name FROM koinly_wallets')}
  rows = []
  years = {}
  for r in store.conn.execute('SELECT * FROM koinly_transactions ORDER BY date DESC, id'):
    side = lambda s: None if r[f'{s}_amount'] is None else {
      'wallet': wallets.get(r[f'{s}_wallet'], r[f'{s}_wallet']), 'amount': r[f'{s}_amount'], 'currency': r[f'{s}_currency']}
    rows.append({'id': r['id'], 'date': r['date'], 'type': r['type'], 'label': r['label'],
                 'from': side('from'), 'to': side('to'), 'fee': side('fee'),
                 'net_value': r['net_value'], 'fee_value': r['fee_value'], 'gain': r['gain'],
                 'description': r['description'], 'txhash': r['txhash'],
                 'missing_rates': bool(r['missing_rates']), 'missing_cost_basis': bool(r['missing_cost_basis'])})
    y = years.setdefault(tax_year(r['date']), {'year': tax_year(r['date']), 'count': 0, 'disposals': 0, 'gain': Decimal(0),
                                              'income': Decimal(0), 'missing': 0})
    y['count'] += 1
    if r['gain']:
      y['disposals'] += 1
      y['gain'] += r['gain']
    if r['label'] in INCOME_LABELS and r['net_value']:
      y['income'] += r['net_value']
    y['missing'] += bool(r['missing_rates'] or r['missing_cost_basis'])
  for k in store.conn.execute('SELECT year, capital_gains_net, disposals, income_total FROM koinly_tax_years'):
    if k['year'] in years:
      years[k['year']]['koinly'] = {'gain': k['capital_gains_net'], 'disposals': k['disposals'], 'income': k['income_total']}
  settings = store.conn.execute('SELECT imported_at, portfolio FROM koinly_settings').fetchone()
  synced = max((w['synced_at'] for w in store.conn.execute('SELECT synced_at FROM koinly_wallets') if w['synced_at']), default=None)
  return {'imported_at': settings['imported_at'] if settings else None, 'synced_at': synced,
          'wallets': sorted(set(wallets.values())), 'years': sorted(years.values(), key=lambda y: -y['year']),
          'transactions': rows}
