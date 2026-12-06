// Live pipeline as a diagram: agents light up as they work, the lines between them flow while data moves.
// Mirrors the LangGraph graph. On narrow screens the plain list (Progress) is shown instead (CSS).
import { isRunning, PREV, STEPS } from './Progress.jsx'

const NODES = {
  parse:            { col: 0, row: 0, of: 1, icon: '💬', short: 'Question agent' },
  internal_context: { col: 1, row: 0, of: 2, icon: '📄', short: 'Contract terms' },
  external_context: { col: 1, row: 1, of: 2, icon: '🌍', short: 'Market agent' },
  simulate:         { col: 2, row: 0, of: 1, icon: '🧮', short: 'Calculator' },
  route:            { col: 3, row: 0, of: 1, icon: '🔀', short: 'Router' },
  workforce_agent:  { col: 4, row: 0, of: 4, icon: '👥', short: 'Workforce' },
  commercial_agent: { col: 4, row: 1, of: 4, icon: '🤝', short: 'Customers & suppliers' },
  treasury_agent:   { col: 4, row: 2, of: 4, icon: '🏦', short: 'Treasury' },
  risk_review:      { col: 4, row: 3, of: 4, icon: '⚖️', short: 'Contract risks' },
  synthesis:        { col: 5, row: 0, of: 1, icon: '✍️', short: 'Brief writer' },
  mitigation_check: { col: 6, row: 0, of: 1, icon: '🔁', short: 'Options re-test' },
}
const COLS = 7
const pos = (id) => {
  const n = NODES[id]
  return { x: ((n.col + 0.5) / COLS) * 100, y: ((n.row + 0.5) / n.of) * 100 }
}

export default function Pipeline({ done, skipped = {}, active }) {
  const state = (id) => (done[id] != null ? (skipped[id] ? 'skipped' : 'done') : isRunning(id, done, active) ? 'running' : 'idle')
  const edges = Object.entries(PREV).flatMap(([to, froms]) => froms.map((from) => ({ from, to })))
  return (
    <div className="pipe" role="img" aria-label="Pipeline diagram; the step list below gives the same information">
      <svg className="pipe-lines" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        {edges.map(({ from, to }) => {
          const a = pos(from), b = pos(to)
          const mid = (a.x + b.x) / 2
          const s = state(to)
          const cls = state(from) !== 'done' && state(from) !== 'skipped' ? 'idle'
            : s === 'running' ? 'flow' : s === 'skipped' || state(from) === 'skipped' ? 'off' : s === 'done' ? 'lit' : 'idle'
          return <path key={from + to} className={`edge ${cls}`} vectorEffect="non-scaling-stroke"
                       d={`M ${a.x} ${a.y} C ${mid} ${a.y}, ${mid} ${b.y}, ${b.x} ${b.y}`} />
        })}
      </svg>
      {STEPS.map((s) => {
        const p = pos(s.id), st = state(s.id)
        return (
          <div key={s.id} className={`node ${st}`} style={{ left: `${p.x}%`, top: `${p.y}%` }}
               title={`${s.label} · ${s.who}`}>
            <span className="node-icon" aria-hidden="true">{st === 'running' ? <span className="spinner" /> : NODES[s.id].icon}</span>
            <span className="node-text">
              <span className="node-name">{NODES[s.id].short}</span>
              <span className="node-meta">
                {st === 'done' ? `✓ ${done[s.id].toFixed(1)}s` : st === 'skipped' ? '– not needed' : st === 'running' ? 'working…' : s.who}
              </span>
            </span>
          </div>
        )
      })}
    </div>
  )
}
