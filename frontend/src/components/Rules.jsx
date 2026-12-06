import { useState } from 'react'
import { addConstraint, deleteConstraint } from '../api.js'
import { Card } from './Basics.jsx'

const ICON = { max_price_increase_pct: '🏷', extra_credit_line_egp: '🏦', note: '📝' }

// The C-suite feedback loop: rules typed by the CFO, saved in the database, applied to every scenario.
export default function Rules({ rules, onChange, disabled }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  const add = async () => {
    if (!text.trim() || busy) return
    setBusy(true); setError(null)
    try {
      await addConstraint(text.trim())
      setText('')
      onChange()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const remove = async (id) => { await deleteConstraint(id); onChange() }

  return (
    <Card title="CFO rules" subtitle="Your feedback is saved and applied to every scenario">
      {rules.length === 0 && <p className="muted small">No rules yet. Example: “We cannot raise prices by more than 10%”.</p>}
      <ul className="rules">
        {rules.map((r) => (
          <li key={r.id}>
            <span className="rule-icon" aria-hidden="true">{ICON[r.type] || '📝'}</span>
            <div className="rule-body">
              <div>“{r.text}”</div>
              <div className="muted small">{r.summary}</div>
            </div>
            <button className="x-btn" onClick={() => remove(r.id)} disabled={disabled} aria-label={`Remove rule: ${r.text}`}>✕</button>
          </li>
        ))}
      </ul>
      <div className="rule-add">
        <input value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && add()}
               placeholder="Add a rule or feedback…" disabled={busy || disabled} />
        <button className="small-btn" onClick={add} disabled={busy || disabled || !text.trim()}>{busy ? 'Saving…' : 'Add'}</button>
      </div>
      {error && <p className="small down-bad">{error}</p>}
    </Card>
  )
}
