import { useEffect, useMemo, useState } from 'react'
import { koinlyApi, type KoinlySide, type KoinlyTransaction } from '../api'
import { useMoney } from '../Currency'
import { useAsync } from '../hooks'
import { units } from '../format'

const yearLabel = (y: number) => `${y}–${String(y + 1).slice(2)}`
const taxYear = (date: string) => Number(date.slice(0, 4)) - (date.slice(5, 10) >= '04-06' ? 0 : 1)
const dateLabel = (d: string) => new Date(d).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
const typeLabel = (t: KoinlyTransaction) => (t.label ?? t.type).replace(/_/g, ' ')
const MIN_VALUES: [number, string][] = [[0, 'Any value'], [1, '≥ £1'], [100, '≥ £100'], [1000, '≥ £1k']]

export function Koinly() {
  const { moneyExact: money, hidden } = useMoney()
  const { data, error, loading } = useAsync(koinlyApi.overview, [])
  const [year, setYear] = useState<number | null>(null)
  const [type, setType] = useState('')
  const [wallet, setWallet] = useState('')
  const [search, setSearch] = useState('')
  const [minValue, setMinValue] = useState(1)  // the long tail is dust and spam airdrops
  const [onlyGains, setOnlyGains] = useState(false)
  const [limit, setLimit] = useState(100)
  useEffect(() => { setLimit(100) }, [year, type, wallet, search, minValue, onlyGains])

  const types = useMemo(() => [...new Set(data?.transactions.map(typeLabel) ?? [])].sort(), [data])
  const filtered = useMemo(() => (data?.transactions ?? []).filter(t =>
    (year === null || taxYear(t.date) === year) && (!type || typeLabel(t) === type)
    && (!wallet || [t.from, t.to].some(s => s?.wallet === wallet))
    && Math.abs(t.net_value ?? 0) >= minValue && (!onlyGains || !!t.gain)
    && (!search || `${t.from?.currency ?? ''} ${t.to?.currency ?? ''} ${t.description ?? ''} ${t.txhash ?? ''} ${t.id}`.toLowerCase().includes(search.toLowerCase()))
  ), [data, year, type, wallet, search, minValue, onlyGains])

  const side = (s: KoinlySide | null) => s && <span className="koinly-side">
    <b>{hidden ? '••••' : units(Number(s.amount))} {s.currency}</b><span className="small muted">{s.wallet}</span></span>

  return <div className="page spending-page">
    <div className="spending-heading"><div><p className="hero-hello">Imported from Koinly</p><h1>Crypto tax</h1>
      <p className="muted">{data ? `${data.transactions.length} transactions · Koinly last synced ${data.synced_at ? dateLabel(data.synced_at) : 'never'}` : 'Your crypto history and the gains Koinly worked out.'}</p></div></div>
    {error && <div className="banner bad" role="alert">{error}</div>}
    {loading ? <div className="loading-card">Loading Koinly history…</div> : data && !data.transactions.length
      ? <section className="card"><p className="empty">Nothing imported yet. Run <code>python -m networth koinly-import &lt;folder&gt;</code> (see docs/koinly.md).</p></section>
      : data && <>
      <section className="card"><div className="card-head"><h3>🧮 By tax year</h3><span className="small muted">UK tax years, 6 April to 5 April · click a year to filter</span></div>
        <div className="spending-table-wrap"><table className="spending-table"><thead><tr><th>Tax year</th><th className="transaction-amount">Transactions</th><th className="transaction-amount">Disposals</th><th className="transaction-amount">Capital gain</th><th className="transaction-amount">Income</th><th className="transaction-amount">Koinly's summary</th><th className="transaction-amount">Missing prices / cost</th></tr></thead>
          <tbody>{data.years.map(y => <tr key={y.year} className={`koinly-year ${year === y.year ? 'selected' : ''}`} onClick={() => setYear(year === y.year ? null : y.year)}>
            <td><b>{yearLabel(y.year)}</b></td><td className="transaction-amount">{y.count}</td><td className="transaction-amount">{y.disposals}</td>
            <td className={`transaction-amount ${y.gain >= 0 ? 'up' : 'down'}`}>{money(Number(y.gain))}</td><td className="transaction-amount">{money(Number(y.income))}</td>
            <td className="transaction-amount small muted">{y.koinly ? `${money(Number(y.koinly.gain))} gain · ${money(Number(y.koinly.income))} income` : 'not computed'}</td>
            <td className={`transaction-amount ${y.missing ? 'down' : 'muted'}`}>{y.missing || '—'}</td></tr>)}</tbody></table></div>
        <p className="small muted">Gain and income are summed from Koinly's per-transaction figures. Koinly only computes its own summary for recent years on the free plan. Years with missing prices or cost basis are the least reliable.</p>
      </section>
      <section className="card"><div className="card-head wrap"><h3>🪙 Transactions <span className="muted small">{filtered.length}</span></h3>{year !== null && <button className="btn" onClick={() => setYear(null)}>{yearLabel(year)} ✕</button>}</div>
        <div className="spending-controls transaction-filters">
          <input aria-label="Search transactions" placeholder="Search coin, hash, description…" value={search} onChange={e => setSearch(e.target.value)} />
          <select aria-label="Type" value={type} onChange={e => setType(e.target.value)}><option value="">All types</option>{types.map(t => <option key={t}>{t}</option>)}</select>
          <select aria-label="Wallet" value={wallet} onChange={e => setWallet(e.target.value)}><option value="">All wallets</option>{data.wallets.map(w => <option key={w}>{w}</option>)}</select>
          <select aria-label="Minimum value" value={minValue} onChange={e => setMinValue(Number(e.target.value))}>{MIN_VALUES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
          <label className="spending-check"><input type="checkbox" checked={onlyGains} onChange={e => setOnlyGains(e.target.checked)} /> Only gains/losses</label>
        </div>
        <div className="spending-table-wrap"><table className="spending-table"><thead><tr><th>Date</th><th>Type</th><th>Sent</th><th>Received</th><th className="transaction-amount">Value</th><th className="transaction-amount">Gain</th></tr></thead>
          <tbody>{filtered.slice(0, limit).map(t => <tr key={t.id}>
            <td className="transaction-date">{dateLabel(t.date)}</td>
            <td><span className="spending-badge">{typeLabel(t)}</span>{(t.missing_rates || t.missing_cost_basis) && <span className="spending-badge koinly-warn" title={t.missing_rates ? 'Koinly has no price for this' : 'Koinly has no cost basis for this'}>{t.missing_rates ? 'no price' : 'no cost'}</span>}{t.description && !hidden && <span className="small muted transaction-description">{t.description}</span>}</td>
            <td>{side(t.from)}</td><td>{side(t.to)}</td>
            <td className="transaction-amount">{t.net_value === null ? '—' : money(Number(t.net_value))}</td>
            <td className={`transaction-amount ${!t.gain ? 'muted' : t.gain > 0 ? 'up' : 'down'}`}>{t.gain ? money(Number(t.gain)) : '—'}</td></tr>)}</tbody></table></div>
        {!filtered.length && <p className="empty">No transactions match this view.</p>}
        {filtered.length > limit && <div className="spending-show-more"><button className="btn" onClick={() => setLimit(limit + 100)}>Show 100 more</button></div>}
      </section>
    </>}
  </div>
}
