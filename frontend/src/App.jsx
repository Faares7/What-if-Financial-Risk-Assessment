import { useCallback, useEffect, useRef, useState } from 'react'
import { getConstraints, getExamples, getHealth, streamScenario } from './api.js'
import { Card, Term } from './components/Basics.jsx'
import { Brief, Market, Mitigations, RedFlags, Trace, Understood } from './components/Insights.jsx'
import { Covenants, ImpactChart, KpiTiles } from './components/Numbers.jsx'
import Progress from './components/Progress.jsx'
import QuestionBar from './components/QuestionBar.jsx'
import Rules from './components/Rules.jsx'

export default function App() {
  const [health, setHealth] = useState(null)
  const [examples, setExamples] = useState([])
  const [rules, setRules] = useState([])
  const [running, setRunning] = useState(false)
  const [done, setDone] = useState({})
  const [elapsed, setElapsed] = useState(null)
  const [report, setReport] = useState(null)
  const [error, setError] = useState(null)
  const last = useRef({ question: '', overrides: {} })

  const refresh = useCallback(() => {
    getConstraints().then(setRules).catch(() => {})
    getExamples().then(setExamples).catch(() => {})
  }, [])

  useEffect(() => {
    refresh()
    const poll = () => getHealth().then((h) => {
      setHealth(h)
      if (h.warmup?.status === 'warming' || h.warmup?.status === 'not started') setTimeout(poll, 2000)
    }).catch(() => setHealth(false))
    poll()
  }, [refresh])

  const run = async (question, overrides = {}, useSaved = true) => {
    last.current = { question, overrides }
    setRunning(true); setDone({}); setError(null); setElapsed(null)
    const t0 = performance.now()
    try {
      await streamScenario({ question, overrides, useSaved }, (ev) => {
        if (ev.type === 'step') setDone((d) => ({ ...d, [ev.step]: ev.seconds ?? 0 }))
        else if (ev.type === 'report') setReport(ev.report)
        else if (ev.type === 'error') setError(ev.message)
      })
    } catch (e) {
      setError(e.message)
    } finally {
      setElapsed((performance.now() - t0) / 1000)
      setRunning(false)
      refresh()
    }
  }

  const warm = health?.warmup?.status
  const ready = health && health.backend === 'ok' && health.ollama
  const healthText = health == null ? 'Checking…'
    : !ready ? '● AI offline'
    : warm === 'ready' ? '● AI ready (local)'
    : warm?.startsWith('failed') ? '● AI warm-up failed'
    : '● Warming up AI…'

  return (
    <main className="page">
      <header className="top">
        <div>
          <h1>What-If Financial Simulator</h1>
          <p className="sub">Delta Nile Manufacturing (fictional) · stress test in plain English · runs fully on this laptop</p>
        </div>
        <span className={`health ${ready && warm === 'ready' ? 'ok' : ready ? 'warming' : 'bad'}`}>
          {healthText}{health?.offline_mode ? ' · offline mode' : ''}
        </span>
      </header>

      <div className="top-grid">
        <QuestionBar onRun={(q) => run(q)} running={running} examples={examples} />
        <Rules rules={rules} onChange={refresh} disabled={running} />
      </div>

      {(running || elapsed != null) && (
        <Card title="Pipeline" subtitle="Agents → calculator → agents"
              right={report?.from_saved && !running
                ? <span className="tag">⚡ saved result · {new Date(report.saved_at).toLocaleTimeString()}</span> : null}>
          <Progress done={done} active={running} elapsed={running ? null : elapsed} />
          {report?.from_saved && !running && (
            <button className="small-btn" onClick={() => run(last.current.question, last.current.overrides, false)}>
              Run fresh with the live AI
            </button>
          )}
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
            <Mitigations items={report.mitigations} rules={report.constraints} />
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
            and proposes options that the calculator re-tests. Rules you add on the right are remembered and applied to every run.</p>
        </Card>
      )}
    </main>
  )
}
