import { Area, ComposedChart, CartesianGrid, Legend, Line, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { money } from '../format.js'
import { useTheme } from '../theme.js'
import { Card, Collapsible, Term } from './Basics.jsx'
import { ChartTip } from './Numbers.jsx'

const ORDER = ['treasury', 'workforce', 'commercial']
const ICON = { treasury: '🏦', workforce: '👥', commercial: '🤝' }

// Findings from the specialist team. Agents the router did not need are listed, greyed out, with the reason.
export function Team({ team = {} }) {
  const agents = ORDER.filter((k) => team[k]?.ran)
  const off = ORDER.filter((k) => team[k] && !team[k].ran)
  if (!agents.length && !off.length) return null
  return (
    <Card title="Specialist team" subtitle="Each agent read only its own data and the calculator's results; every number was checked">
      <div className="team" style={{ '--n': agents.length }}>
        {agents.map((k, i) => {
          const a = team[k]
          return (
            <div key={k} className={`agent agent-${k} ${a.ran ? '' : 'agent-off'}`} style={{ '--i': i }}>
              <div className="agent-head">
                <span className="agent-avatar" aria-hidden="true">{ICON[k]}</span>
                <div>
                  <div className="strong">{a.agent}</div>
                  <div className="muted small">{a.ran ? `Called because: ${a.reason}` : `Not needed: ${a.reason}`}</div>
                </div>
              </div>
              {a.ran && a.findings.length === 0 && <p className="muted small">No findings passed the checks.</p>}
              <ul className="findings">
                {a.findings.map((f, j) => (
                  <li key={j} style={{ '--j': j }}>
                    <div className="strong">{f.title}</div>
                    <div className="small">{f.detail}</div>
                    <span className="tag" title={f.source_checked ? 'Source checked' : 'The AI named an unknown source; shown as calculator results'}>
                      {f.source_checked ? '✓ ' : ''}{f.source}
                    </span>
                    {f.auto && <span className="muted small">Written by the software: the AI's findings did not pass the checks</span>}
                  </li>
                ))}
              </ul>
              {a.dropped > 0 && (
                <div className="muted small" title={(a.removed || []).map((x) => `${x.why}: ${x.text}`).join('\n\n')}>
                  {a.dropped} AI finding(s) removed by the checks (hover to see why).
                </div>
              )}
            </div>
          )
        })}
      </div>
      {off.length > 0 && (
        <div className="agents-off">
          {off.map((k) => (
            <span key={k} className="agent-chip">
              <span aria-hidden="true">{ICON[k]}</span> {team[k].agent}: not needed ({team[k].reason})
            </span>
          ))}
        </div>
      )}
    </Card>
  )
}

// Month-by-month cash, today's plan vs scenario, with the loan's minimum-cash line and a red danger zone below it.
export function MonthlyCash({ monthly }) {
  const { c } = useTheme()
  const min = monthly.minimum_cash
  const data = monthly.scenario.map((m, i) => ({ month: m.month, Today: monthly.baseline[i]?.cash, Scenario: m.cash }))
  const low = monthly.scenario.reduce((a, b) => (b.cash < a.cash ? b : a))
  const below = monthly.scenario.filter((m) => min != null && m.cash < min).map((m) => m.month)
  const floor = Math.min(0, ...data.map((d) => Math.min(d.Today ?? 0, d.Scenario ?? 0)))
  return (
    <Card title="Cash, month by month" subtitle="EGP millions at the end of each month · the loan requires a minimum at all times">
      <div className="cash-status">
        {below.length
          ? <span className="status bad">✕ Below the minimum in: {below.join(', ')}</span>
          : <span className="status good">✓ Above the minimum every month</span>}
        <span className="muted small">Tightest month: <b>{low.month}</b> ({money(low.cash)})</span>
      </div>
      <div className="chart">
        <ResponsiveContainer width="100%" height={280}>
          <ComposedChart data={data} margin={{ top: 16, right: 16, bottom: 0, left: 0 }}>
            <defs>
              <linearGradient id="scenFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={c.scenario} stopOpacity={0.35} />
                <stop offset="100%" stopColor={c.scenario} stopOpacity={0.02} />
              </linearGradient>
            </defs>
            <CartesianGrid vertical={false} stroke={c.grid} />
            {min != null && <ReferenceArea y1={floor} y2={min} fill={c.dangerFill} stroke="none" ifOverflow="extendDomain" />}
            <XAxis dataKey="month" tick={{ fill: c.ink2, fontSize: 12 }} axisLine={{ stroke: c.axis }} tickLine={false} />
            <YAxis tick={{ fill: c.ink2, fontSize: 12 }} axisLine={false} tickLine={false} width={48} />
            {min != null && (
              <ReferenceLine y={min} stroke={c.ink} strokeDasharray="5 4"
                             label={{ value: `Minimum ${money(min)}`, position: 'insideBottomLeft', fill: c.ink, fontSize: 12 }} />
            )}
            <Tooltip content={<ChartTip />} cursor={{ stroke: c.axis }} />
            <Legend wrapperStyle={{ fontSize: 13, color: c.ink2 }}
                    payload={[{ value: 'Today', type: 'line', color: c.baseline }, { value: 'Scenario', type: 'line', color: c.scenario }]} />
            <Area type="monotone" dataKey="Scenario" stroke="none" fill="url(#scenFill)" legendType="none" name=""
                  tooltipType="none" animationDuration={1200} />
            <Line type="monotone" dataKey="Today" stroke={c.baseline} strokeWidth={2} dot={{ r: 4, fill: c.baseline, stroke: c.surface, strokeWidth: 2 }}
                  activeDot={{ r: 6 }} animationDuration={1000} />
            <Line type="monotone" dataKey="Scenario" stroke={c.scenario} strokeWidth={2.5} dot={{ r: 4, fill: c.scenario, stroke: c.surface, strokeWidth: 2 }}
                  activeDot={{ r: 6 }} animationDuration={1200} animationBegin={300} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <Collapsible title="Show as a table">
        <table className="table compact">
          <thead><tr><th>Month</th><th className="right">Today</th><th className="right">Scenario</th></tr></thead>
          <tbody>{data.map((r) => (
            <tr key={r.month} className={min != null && r.Scenario < min ? 'row-bad' : ''}>
              <td>{r.month}</td><td className="right">{money(r.Today)}</td><td className="right">{money(r.Scenario)}</td>
            </tr>
          ))}</tbody>
        </table>
      </Collapsible>
    </Card>
  )
}

const fmtLever = (b, v) => (v == null ? 'n/a'
  : b.unit === 'rate' ? v.toFixed(2)
    : b.unit === 'bps' ? `${v >= 0 ? '+' : ''}${(v / 100).toFixed(2)}%`
      : `${v >= 0 ? '+' : ''}${v.toFixed(1)}%`)

const LEVER_ICON = { usd_egp_rate: '💵', volume_change_pct: '📦', egp_rate_change_bps: '🏛️', input_cost_change_pct: '🧪' }

// How far each lever can move before a promise breaks (or must move to fix things). Found by the calculator.
export function BreakEven({ items }) {
  if (!items.length) return null
  return (
    <Card title={<Term name="Break-even">How much room is left?</Term>}
          subtitle="Found by the calculator: how far each number can move before a loan promise breaks">
      <div className="levers">
        {items.map((b) => {
          const bad = b.kind === 'fix_at' || b.kind === 'cannot_fix'
          return (
            <div key={b.lever} className={`lever ${bad ? 'lever-bad' : b.kind === 'safe' ? 'lever-safe' : ''}`}>
              <div className="lever-head">
                <span aria-hidden="true">{LEVER_ICON[b.lever] || '•'}</span>
                <span className="strong">{b.label}</span>
              </div>
              <div className="lever-nums">
                <div><div className="mini-title">Now</div><div className="lever-v">{fmtLever(b, b.now)}</div></div>
                <div className="lever-arrow" aria-hidden="true">→</div>
                <div><div className="mini-title">Tipping point</div><div className="lever-v strong">{b.limit == null ? '–' : fmtLever(b, b.limit)}</div></div>
              </div>
              <div className="small">
                {b.kind === 'breaks_at' && <span className="status warnish">⚠ Breaks: {b.promise}</span>}
                {b.kind === 'fix_at' && <span className="status warnish">⚠ Must reach this for all promises to be kept again</span>}
                {b.kind === 'safe' && <span className="status good">✓ No break within a realistic range</span>}
                {b.kind === 'cannot_fix' && <span className="status bad">✕ Cannot fix the broken promises on its own</span>}
              </div>
            </div>
          )
        })}
      </div>
    </Card>
  )
}
