import { useState } from 'react'

export default function QuestionBar({ onRun, running, examples = [] }) {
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
        {examples.map((e) => (
          <button key={e.label} className="chip" onClick={() => submit(e.question)} disabled={running}
                  title={e.saved ? 'Result saved: shows instantly' : 'Runs live (about 30 seconds)'}>
            {e.saved && <span aria-hidden="true">⚡ </span>}{e.label}
          </button>
        ))}
      </div>
    </div>
  )
}
