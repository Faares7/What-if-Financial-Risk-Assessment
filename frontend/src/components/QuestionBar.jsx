import { useState } from 'react'

export const EXAMPLES = [
  { label: 'Dollar jumps to 70', q: 'What happens if USD/EGP jumps from 50 to 70?' },
  { label: 'Rates +2%', q: 'What if interest rates rise by 2%?' },
  { label: 'Sales −20%', q: 'What if our sales drop by 20%?' },
  { label: 'Combined shock', q: 'What if the pound loses 25%, interest rates rise 3% and sales fall 10%?' },
]

export default function QuestionBar({ onRun, running }) {
  const [text, setText] = useState('')
  const submit = (q) => {
    const question = (q ?? text).trim()
    if (!question || running) return
    setText(question)
    onRun(question)
  }
  return (
    <div className="question card">
      <label htmlFor="q" className="q-label">Ask a what-if question</label>
      <div className="q-row">
        <input
          id="q"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && submit()}
          placeholder='e.g. "What if USD/EGP jumps from 50 to 70?"'
          disabled={running}
        />
        <button onClick={() => submit()} disabled={running || !text.trim()}>
          {running ? 'Running…' : 'Run scenario'}
        </button>
      </div>
      <div className="examples">
        <span className="muted small">Try:</span>
        {EXAMPLES.map((e) => (
          <button key={e.label} className="chip" onClick={() => submit(e.q)} disabled={running}>
            {e.label}
          </button>
        ))}
      </div>
    </div>
  )
}
