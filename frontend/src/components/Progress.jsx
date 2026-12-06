// Live pipeline progress: one row per step, filled in as server-sent events arrive.
export const STEPS = [
  { id: 'parse', label: 'Understanding the question', who: 'AI' },
  { id: 'internal_context', label: 'Reading contract terms', who: 'Contracts' },
  { id: 'external_context', label: 'Checking the market', who: 'Live data + AI' },
  { id: 'simulate', label: 'Calculating the impact', who: 'Calculator' },
  { id: 'risk_review', label: 'Finding contract risks', who: 'AI + contract search' },
  { id: 'synthesis', label: 'Writing the executive brief', who: 'AI' },
  { id: 'mitigation_check', label: 'Re-testing each option', who: 'Calculator' },
]

const AFTER = {   // which steps can start once a step is done (mirrors the LangGraph graph)
  parse: ['internal_context', 'external_context'],
  internal_context: [], external_context: [],
  simulate: ['risk_review'], risk_review: ['synthesis'], synthesis: ['mitigation_check'], mitigation_check: [],
}

function isRunning(id, done, active) {
  if (done[id] != null || !active) return false
  if (id === 'parse') return true
  if (id === 'simulate') return done.internal_context != null && done.external_context != null
  return Object.entries(AFTER).some(([from, next]) => next.includes(id) && done[from] != null)
}

export default function Progress({ done, active, elapsed }) {
  return (
    <ol className="progress">
      {STEPS.map((s) => {
        const finished = done[s.id] != null
        const running = isRunning(s.id, done, active)
        return (
          <li key={s.id} className={finished ? 'done' : running ? 'running' : ''}>
            <span className="p-icon">{finished ? '✓' : running ? <span className="spinner" /> : '○'}</span>
            <span className="p-label">{s.label}</span>
            <span className="p-who">{s.who}</span>
            <span className="p-time">{finished ? `${done[s.id].toFixed(1)}s` : ''}</span>
          </li>
        )
      })}
      {elapsed != null && <li className="p-total">Total {elapsed.toFixed(1)}s</li>}
    </ol>
  )
}
