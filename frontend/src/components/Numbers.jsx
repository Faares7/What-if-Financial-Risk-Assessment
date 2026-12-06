import { useEffect, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Legend, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { fmtKpi, KPI, money } from '../format.js'
import { useCountUp, useTheme } from '../theme.js'
import { Card, Citation, Collapsible, Status, Term } from './Basics.jsx'

const TILES = [
  { key: 'ebitda', label: 'Operating profit' },
  { key: 'net_income', label: 'Net profit' },
  { key: 'dscr', label: 'Loan payment coverage' },
  { key: 'leverage', label: 'Debt-to-profit (years)' },
  { key: 'cash_low', label: 'Lowest cash in the year' },
  { key: 'runway_months', label: 'Cash runway' },
]

function Tile({ k, label, r }) {
  const meta = KPI[k]
  const shown = useCountUp(r.shocked, r.baseline ?? r.shocked)
  const change = r.change
  const better = change == null || Math.abs(change) < 1e-9 ? null : (change > 0) === meta.up
  const pctChange = r.baseline ? ((r.shocked - r.baseline) / Math.abs(r.baseline)) * 100 : null
  const top = Math.max(Math.abs(r.baseline ?? 0), Math.abs(r.shocked ?? 0)) || 1
  return (
    <div className={`tile ${better == null ? '' : better ? 'tile-good' : 'tile-bad'}`}>
      <div className="tile-label">{meta.term ? <Term name={meta.term}>{label}</Term> : label}</div>
      <div className="tile-value">{fmtKpi(k, r.shocked == null ? null : shown)}</div>
      <div className="tile-sub">
        <span className="muted">
          {k === 'runway_months' && r.baseline == null ? 'was: not burning cash' : `was ${fmtKpi(k, r.baseline)}`}
        </span>
        {better != null && (
          <span className={`delta ${better ? 'up-good' : 'down-bad'}`}>
            {better ? '▲' : '▼'} {pctChange != null && Number.isFinite(pctChange) ? `${Math.abs(pctChange).toFixed(1)}% ` : ''}{better ? 'better' : 'worse'}
          </span>
        )}
      </div>
      {r.baseline != null && r.shocked != null && (
        <div className="tile-bars" aria-hidden="true">
          <span className="tb tb-base" style={{ '--w': `${(Math.abs(r.baseline) / top) * 100}%` }} />
          <span className="tb tb-scen" style={{ '--w': `${(Math.abs(r.shocked) / top) * 100}%` }} />
        </div>
      )}
    </div>
  )
}

export function KpiTiles({ comparison }) {
  const byKey = Object.fromEntries(comparison.map((r) => [r.key, r]))
  return (
    <div className="tiles">
      {TILES.filter((t) => byKey[t.key]).map(({ key, label }) => <Tile key={key} k={key} label={label} r={byKey[key]} />)}
      <div className="tiles-legend muted small">
        <span><span className="swatch base" />Today</span><span><span className="swatch scen" />Scenario</span>
      </div>
    </div>
  )
}

// Half-circle gauge. The needle starts at today's value and swings to the scenario value.
function Gauge({ c, today }) {
  const { c: col } = useTheme()
  const isCash = c.metric.startsWith('cash')
  const max = Math.max(c.threshold * 2, (today ?? 0) * 1.15, (c.value ?? 0) * 1.15)
  const frac = (v) => Math.min(1, Math.max(0, (v ?? 0) / max))
  const ang = (v) => -90 + frac(v) * 180
  const [needle, setNeedle] = useState(ang(today ?? c.value))
  useEffect(() => { const t = setTimeout(() => setNeedle(ang(c.value)), 150); return () => clearTimeout(t) }, [c.value])
  const R = 80, cx = 100, cy = 96
  const pt = (f) => [cx + R * Math.cos(Math.PI * (1 - f)), cy - R * Math.sin(Math.PI * (1 - f))]
  const arc = (f0, f1) => { const [x0, y0] = pt(f0), [x1, y1] = pt(f1); return `M ${x0} ${y0} A ${R} ${R} 0 0 1 ${x1} ${y1}` }
  const t = frac(c.threshold)
  const safeLow = c.op === '>='                    // "at least": safe zone is above the threshold
  const fmt = (v) => (isCash ? money(v) : `${(v ?? 0).toFixed(2)}x`)
  const [tx, ty] = pt(t), [bx, by] = pt(frac(today))
  return (
    <div className={`gauge ${c.ok ? 'ok' : 'broken'}`}>
      <svg viewBox="0 0 200 112" className="gauge-svg" aria-hidden="true">
        <path d={arc(0, t)} className="g-zone" stroke={safeLow ? col.critical : col.good} />
        <path d={arc(t, 1)} className="g-zone" stroke={safeLow ? col.good : col.critical} />
        <line x1={cx} y1={cy} x2={tx} y2={ty} className="g-thr" />
        {today != null && <circle cx={bx} cy={by} r="5" className="g-today" fill={col.baseline} />}
        <g className="g-needle" style={{ transform: `rotate(${needle}deg)` }}>
          <line x1={cx} y1={cy} x2={cx} y2={cy - R + 8} />
          <circle cx={cx} cy={cy} r="6" />
        </g>
      </svg>
      <div className="gauge-value">{fmt(c.value)}</div>
      <div className="gauge-name">{c.name}</div>
      <div className="gauge-req muted small">needs {c.op} {fmt(c.threshold)} · today {fmt(today)}</div>
      <Status ok={c.ok} okText="KEPT" badText="BROKEN" />
      <div><Citation doc={c.source.doc} clause={c.source.clause} /></div>
    </div>
  )
}

export function Covenants({ covenants, comparison, stepUp }) {
  const baseline = Object.fromEntries(comparison.map((r) => [r.key, r.baseline]))
  return (
    <Card title={<><Term name="Covenant">Loan promises</Term> (covenants)</>}
          subtitle="The needle swings from today (blue dot) to the scenario. Green = safe zone, red = promise broken">
      <div className="gauges">
        {covenants.map((c) => <Gauge key={c.id} c={c} today={baseline[c.metric]} />)}
      </div>
      {stepUp && (
        <div className="banner warn">
          ⚠ <Term name="Step-up">Interest penalty triggered</Term>: debt-to-profit is above 2.5x, so the EGP loan
          interest rises by 1% (EGP Revolving Credit Facility, clause 4.3). Already included in the numbers above.
        </div>
      )}
      <Collapsible title="Show as a table">
        <table className="table">
          <thead><tr><th>Promise</th><th>Required</th><th>Today</th><th>Scenario</th><th>Status</th></tr></thead>
          <tbody>
            {covenants.map((c) => (
              <tr key={c.id} className={c.ok ? '' : 'row-bad'}>
                <td>{c.name}</td>
                <td>{c.op} {c.metric.startsWith('cash') ? money(c.threshold) : `${c.threshold.toFixed(2)}x`}</td>
                <td>{fmtKpi(c.metric, baseline[c.metric])}</td>
                <td className="strong">{fmtKpi(c.metric, c.value)}</td>
                <td><Status ok={c.ok} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </Collapsible>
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

export function ChartTip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  return (
    <div className="chart-tip">
      <div className="strong">{label}</div>
      {payload.filter((p) => p.name).map((p) => (
        <div key={p.dataKey}><span className="swatch" style={{ background: p.color }} />{p.name}: {money(p.value)}</div>
      ))}
    </div>
  )
}

export function ImpactChart({ comparison }) {
  const { c } = useTheme()
  const byKey = Object.fromEntries(comparison.map((r) => [r.key, r]))
  const data = CHART_ROWS.filter((r) => byKey[r.key]).map((r) => ({
    name: r.label, Today: byKey[r.key].baseline, Scenario: byKey[r.key].shocked,
  }))
  return (
    <Card title="Where the money goes" subtitle="EGP millions per year · today vs scenario">
      <div className="chart">
        <ResponsiveContainer width="100%" height={270}>
          <BarChart data={data} barGap={2} barCategoryGap="28%" margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke={c.grid} />
            <XAxis dataKey="name" tick={{ fill: c.ink2, fontSize: 12 }} axisLine={{ stroke: c.axis }} tickLine={false} />
            <YAxis tick={{ fill: c.ink2, fontSize: 12 }} axisLine={false} tickLine={false} width={48} />
            <ReferenceLine y={0} stroke={c.axis} />
            <Tooltip content={<ChartTip />} cursor={{ fill: 'rgba(127,127,127,0.08)' }} />
            <Legend iconType="square" wrapperStyle={{ fontSize: 13, color: c.ink2 }} />
            <Bar dataKey="Today" fill={c.baseline} radius={[4, 4, 0, 0]} maxBarSize={36} animationDuration={900} />
            <Bar dataKey="Scenario" fill={c.scenario} radius={[4, 4, 0, 0]} maxBarSize={36} animationDuration={900} animationBegin={250} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <Collapsible title="Show as a table">
        <table className="table compact">
          <thead><tr><th /><th className="right">Today</th><th className="right">Scenario</th></tr></thead>
          <tbody>{data.map((r) => (
            <tr key={r.name}><td>{r.name}</td><td className="right">{money(r.Today)}</td><td className="right">{money(r.Scenario)}</td></tr>
          ))}</tbody>
        </table>
      </Collapsible>
    </Card>
  )
}
