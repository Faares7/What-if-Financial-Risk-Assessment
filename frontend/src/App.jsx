import { useEffect, useRef, useState } from 'react'
import { getHealth, streamScenario } from './api.js'
import { Card, Term } from './components/Basics.jsx'
import { Brief, Market, Mitigations, RedFlags, Trace, Understood } from './components/Insights.jsx'
import { Covenants, ImpactChart, KpiTiles } from './components/Numbers.jsx'
import Progress from './components/Progress.jsx'
import QuestionBar from './components/QuestionBar.jsx'

export default function App() {
  const [health, setHealth] = useState(null)
  const [running, setRunning] = useState(false)
  const [done, setDone] = useState({})
  const [elapsed, setElapsed] = useState(null)
  const [report, setReport] = useState(null)
  const [error, setError] = useState(null)
  const last = useRef({ question: '', overrides: {} })

  useEffect(() => { getHealth().then(setHealth).catch(() => setHealth(false)) }, [])

  const run = async (question, overrides = {}) => {
    last.current = { question, overrides }
    setRunning(true); setDone({}); setError(null); setElapsed(null)
    const t0 = performance.now()
    try {
      await streamScenario({ question, overrides }, (ev) => {
        if (ev.type === 'step') setDone((d) => ({ ...d, [ev.step]: ev.seconds ?? 0 }))
        else if (ev.type === 'report') setReport(ev.report)
        else if (ev.type === 'error') setError(ev.message)
      })
    } catch (e) {
      setError(e.message)
    } finally {
      setElapsed((performance.now() - t0) / 1000)
      setRunning(false)
    }
  }

  const ready = health && health.backend === 'ok' && health.ollama

  return (
    <main className="page">
      <header className="top">
        <div>
          <h1>What-If Financial Simulator</h1>
          <p className="sub">Delta Nile Manufacturing (fictional) · stress test in plain English · runs fully on this laptop</p>
        </div>
        <span className={`health ${ready ? 'ok' : 'bad'}`} title={health ? JSON.stringify(health.models) : ''}>
          {health == null ? 'Checking…' : ready ? '● AI ready (local)' : '● AI offline'}
        </span>
      </header>

      <QuestionBar onRun={(q) => run(q)} running={running} />

      {(running || elapsed != null) && (
        <Card title="Pipeline" subtitle="Agents → calculator → agents">
          <Progress done={done} active={running} elapsed={running ? null : elapsed} />
        </Card>
      )}

      {error && <div className="banner bad-banner">Something went wrong: {error}</div>}

      {report && (
        <div className={`results ${running ? 'stale' : ''}`}>
          <div className="col-main">
            <Brief report={report} />
            <KpiTiles comparison={report.comparison} />
            <Covenants covenants={report.covenants} comparison={report.comparison} stepUp={report.step_up_triggered} />
            <ImpactChart comparison={report.comparison} />
            <RedFlags flags={report.red_flags} />
            <Mitigations items={report.mitigations} />
          </div>
          <aside className="col-side">
            <Understood key={report.question + JSON.stringify(report.assumptions)} report={report}
                        assumptions={report.assumptions} running={running}
                        onRerun={(ov) => run(last.current.question, { ...last.current.overrides, ...ov })} />
            <Market market={report.market} />
            <Trace trace={report.trace} />
          </aside>
        </div>
      )}

      {!report && !running && (
        <Card className="empty">
          <p>Ask a question above, or pick an example. The AI reads the question, the <Term name="Covenant">loan contracts</Term> and
            the market; a calculator computes every number; then the AI explains the damage with exact contract citations
            and proposes options that the calculator re-tests.</p>
        </Card>
      )}
    </main>
  )
}
