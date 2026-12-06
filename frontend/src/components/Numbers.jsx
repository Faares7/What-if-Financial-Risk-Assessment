import { Bar, BarChart, CartesianGrid, Legend, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { fmtKpi, KPI, money } from '../format.js'
import { Card, Citation, Status, Term } from './Basics.jsx'

const TILES = [
  { key: 'ebitda', label: 'Operating profit' },
  { key: 'net_income', label: 'Net profit' },
  { key: 'dscr', label: 'Loan payment coverage' },
  { key: 'leverage', label: 'Debt-to-profit (years)' },
  { key: 'cash_end', label: 'Cash at year end' },
  { key: 'runway_months', label: 'Cash runway' },
]

export function KpiTiles({ comparison }) {
  const byKey = Object.fromEntries(comparison.map((r) => [r.key, r]))
  return (
    <div className="tiles">
      {TILES.map(({ key, label }) => {
        const r = byKey[key]
        if (!r) return null
        const meta = KPI[key]
        const change = r.change
        const better = change == null || Math.abs(change) < 1e-9 ? null : (change > 0) === meta.up
        return (
          <div className="tile" key={key}>
            <div className="tile-label">{meta.term ? <Term name={meta.term}>{label}</Term> : label}</div>
            <div className="tile-value">{fmtKpi(key, r.shocked)}</div>
            <div className="tile-sub">
              <span className="muted">
                {key === 'runway_months' && r.baseline == null ? 'was: not burning cash' : `was ${fmtKpi(key, r.baseline)}`}
              </span>
              {better != null && (
                <span className={`delta ${better ? 'up-good' : 'down-bad'}`}>
                  {better ? '▲ better' : '▼ worse'}
                </span>
              )}
            </div>
          </div>
        )
      })}
    </div>
  )
}

export function Covenants({ covenants, comparison, stepUp }) {
  const baseline = Object.fromEntries(comparison.map((r) => [r.key, r.baseline]))
  return (
    <Card title={<><Term name="Covenant">Loan promises</Term> (covenants)</>}
          subtitle="Checked by the calculator against the thresholds in the loan contract">
      <table className="table">
        <thead>
          <tr><th>Promise</th><th>Required</th><th>Today</th><th>Scenario</th><th>Status</th></tr>
        </thead>
        <tbody>
          {covenants.map((c) => (
            <tr key={c.id} className={c.ok ? '' : 'row-bad'}>
              <td>
                <div>{c.name}</div>
                <Citation doc={c.source.doc} clause={c.source.clause} />
              </td>
              <td>{c.op} {c.metric === 'cash_end' ? money(c.threshold) : `${c.threshold.toFixed(2)}x`}</td>
              <td>{fmtKpi(c.metric, baseline[c.metric])}</td>
              <td className="strong">{fmtKpi(c.metric, c.value)}</td>
              <td><Status ok={c.ok} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      {stepUp && (
        <div className="banner warn">
          ⚠ <Term name="Step-up">Interest penalty triggered</Term>: debt-to-profit is above 2.5x, so the EGP loan
          interest rises by 1% (EGP Revolving Credit Facility, clause 4.3). Already included in the numbers above.
        </div>
      )}
    </Card>
  )
}

const CHART_ROWS = [
  { key: 'ebitda', label: 'Operating profit' },
  { key: 'interest', label: 'Interest paid' },
  { key: 'net_income', label: 'Net profit' },
  { key: 'free_cash_flow', label: 'Cash flow after loans' },
  { key: 'cash_end', label: 'Cash at year end' },
]

function ChartTip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  return (
    <div className="chart-tip">
      <div className="strong">{label}</div>
      {payload.map((p) => (
        <div key={p.dataKey}><span className="swatch" style={{ background: p.color }} />{p.name}: {money(p.value)}</div>
      ))}
    </div>
  )
}

export function ImpactChart({ comparison }) {
  const byKey = Object.fromEntries(comparison.map((r) => [r.key, r]))
  const data = CHART_ROWS.filter((r) => byKey[r.key]).map((r) => ({
    name: r.label, Baseline: byKey[r.key].baseline, Scenario: byKey[r.key].shocked,
  }))
  return (
    <Card title="Where the money goes" subtitle="EGP millions per year · baseline vs scenario">
      <div className="chart">
        <ResponsiveContainer width="100%" height={260}>
          <BarChart data={data} barGap={2} barCategoryGap="28%" margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="#e7e7e7" />
            <XAxis dataKey="name" tick={{ fill: '#666', fontSize: 12 }} axisLine={{ stroke: '#c2c2c2' }} tickLine={false} />
            <YAxis tick={{ fill: '#666', fontSize: 12 }} axisLine={false} tickLine={false} width={48} />
            <ReferenceLine y={0} stroke="#c2c2c2" />
            <Tooltip content={<ChartTip />} cursor={{ fill: 'rgba(0,0,0,0.04)' }} />
            <Legend iconType="square" wrapperStyle={{ fontSize: 13, color: '#666' }} />
            <Bar dataKey="Baseline" fill="#257de0" radius={[4, 4, 0, 0]} maxBarSize={36} />
            <Bar dataKey="Scenario" fill="#f47230" radius={[4, 4, 0, 0]} maxBarSize={36} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </Card>
  )
}
