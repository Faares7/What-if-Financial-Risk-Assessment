// Live pipeline progress: one row per step, filled in as server-sent events arrive.
export const STEPS = [
  { id: 'parse', label: 'Understanding the question', who: 'AI' },
  { id: 'internal_context', label: 'Reading contract terms', who: 'Contracts' },
  { id: 'external_context', label: 'Market agent: checking the market', who: 'Live data + AI' },
  { id: 'simulate', label: 'Calculating the impact, month by month', who: 'Calculator' },
  { id: 'route', label: 'Choosing the specialists', who: 'Router' },
  { id: 'workforce_agent', label: 'Workforce agent', who: 'AI · HR data', team: true },
  { id: 'commercial_agent', label: 'Customers & suppliers agent', who: 'AI · customer/supplier books', team: true },
  { id: 'treasury_agent', label: 'Treasury agent', who: 'AI · cash & loans', team: true },
  { id: 'risk_review', label: 'Contracts agent: finding contract risks', who: 'AI + contract search', team: true },
  { id: 'synthesis', label: 'Writing the executive brief', who: 'AI', after: 'team' },
  { id: 'mitigation_check', label: 'Re-testing each option', who: 'Calculator' },
]

const TEAM = STEPS.filter((s) => s.team).map((s) => s.id)
export const PREV = {   // what each step waits for (mirrors the LangGraph graph)
  internal_context: ['parse'], external_context: ['parse'],
  simulate: ['internal_context', 'external_context'], route: ['simulate'],
  workforce_agent: ['route'], commercial_agent: ['route'], treasury_agent: ['route'], risk_review: ['route'],
  synthesis: TEAM, mitigation_check: ['synthesis'],
}

export function isRunning(id, done, active) {
  if (done[id] != null || !active) return false
  if (id === 'parse') return true
  return (PREV[id] || []).every((p) => done[p] != null)
}

export default function Progress({ done, skipped = {}, active, elapsed }) {
  return (
    <ol className="progress">
      {STEPS.map((s) => {
        const finished = done[s.id] != null
        const skip = finished && skipped[s.id]
        const running = isRunning(s.id, done, active)
        return (
          <li key={s.id} className={`${s.team ? 'team-step ' : ''}${skip ? 'skipped' : finished ? 'done' : running ? 'running' : ''}`}>
            <span className="p-icon">{skip ? '–' : finished ? '✓' : running ? <span className="spinner" /> : '○'}</span>
            <span className="p-label">{s.label}{skip && <span className="muted small"> · not needed for this question</span>}</span>
            <span className="p-who">{s.who}</span>
            <span className="p-time">{finished && !skip ? `${done[s.id].toFixed(1)}s` : ''}</span>
          </li>
        )
      })}
      {elapsed != null && <li className="p-total">Total {elapsed.toFixed(1)}s</li>}
    </ol>
  )
}
