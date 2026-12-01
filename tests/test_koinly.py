import json
import os
from decimal import Decimal

from networth import koinly
from networth.store import Store

WALLET = {'id': 'W1', 'name': 'Coinbase', 'wallet_type': 'exchange', 'txn_count': 2, 'synced_at': '2025-07-17T10:03:09.000Z',
          'display_address': None, 'wallet_service': {'name': 'Coinbase'}, 'reported_balances': {'1': '0.5'}}
BTC = {'id': 1, 'symbol': 'BTC', 'name': 'Bitcoin', 'type': 'crypto', 'icon': 'https://example.invalid/btc.png'}
GBP = {'id': 2, 'symbol': 'GBP', 'name': 'Pound', 'type': 'fiat'}


def write_export(folder, txns, years):
  folder.mkdir()
  (folder / 'txns_p001.json').write_text(json.dumps({'transactions': txns, 'meta': {}}))
  (folder / 'wallets.json').write_text(json.dumps({'wallets': [WALLET]}))
  (folder / 'portfolios.json').write_text(json.dumps({'portfolios': [{'id': 'P', 'base_currency': 'GBP'}]}))
  (folder / 'stats_tax.json').write_text(json.dumps(years))


def test_import_flattens_sides_and_keeps_exact_values(tmp_path):
  sell = {'id': 'T1', 'type': 'sell', 'label': None, 'date': '2024-05-01T10:00:00.000Z',
          'from': {'amount': '0.12345678', 'currency': BTC, 'wallet': WALLET, 'cost_basis': '1000.10'},
          'to': {'amount': '5000.5', 'currency': GBP, 'wallet': WALLET, 'cost_basis': '0.0'},
          'fee': None, 'net_value': '5000.5', 'fee_value': None, 'gain': '4000.4', 'missing_rates': False, 'manual': False}
  deposit = {'id': 'T2', 'type': 'crypto_deposit', 'label': 'reward', 'date': '2024-06-01T10:00:00.000Z',
             'from': None, 'to': {'amount': '0.001', 'currency': BTC, 'wallet': WALLET}, 'net_value': '50', 'gain': None}
  years = {'2023': {'status': None, 'results': None},
           '2024': {'status': 'completed', 'results': {'from': 'a', 'to': 'b', 'capital_gains': {'net': '4000.4', 'disposals': 1},
                                                       'income': {'total': '50'}, 'expenses': {'total': '0'}}}}
  write_export(tmp_path / 'export', [sell, deposit], years)
  store = Store(os.environ['DATABASE_URL'])

  assert koinly.import_export(store, tmp_path / 'export') == {'transactions': 2, 'wallets': 1, 'tax_years': 1}
  row = store.conn.execute("SELECT * FROM koinly_transactions WHERE id='T1'").fetchone()
  assert (row['from_amount'], row['from_currency'], row['from_wallet'], row['to_amount'], row['gain']) == \
         (Decimal('0.12345678'), 'BTC', 'W1', Decimal('5000.5'), Decimal('4000.4'))
  assert row['fee_amount'] is None
  raw = row['raw'] if isinstance(row['raw'], dict) else json.loads(row['raw'])
  assert raw['from']['wallet'] == 'W1' and 'icon' not in raw['from']['currency']
  deposit_row = store.conn.execute("SELECT * FROM koinly_transactions WHERE id='T2'").fetchone()
  assert deposit_row['from_wallet'] is None and deposit_row['label'] == 'reward'
  assert store.conn.execute('SELECT year, capital_gains_net FROM koinly_tax_years').fetchall() == [(2024, Decimal('4000.4'))]

  view = koinly.overview(store)
  assert [t['id'] for t in view['transactions']] == ['T2', 'T1']
  assert view['transactions'][1]['from'] == {'wallet': 'Coinbase', 'amount': Decimal('0.12345678'), 'currency': 'BTC'}
  year = view['years'][0]
  assert (year['year'], year['count'], year['disposals'], year['gain'], year['income']) == (2024, 2, 1, Decimal('4000.4'), Decimal('50'))
  assert year['koinly']['gain'] == Decimal('4000.4')
  assert koinly.tax_year('2025-04-05T23:00:00Z') == 2024 and koinly.tax_year('2025-04-06T00:00:00Z') == 2025

  koinly.import_export(store, tmp_path / 'export')  # re-importing replaces rather than duplicates
  assert store.conn.execute('SELECT count(*) FROM koinly_transactions').fetchone()[0] == 2
  store.conn.close()
