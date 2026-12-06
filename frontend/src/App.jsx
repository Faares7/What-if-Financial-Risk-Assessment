import { useCallback, useEffect, useRef, useState } from 'react'
import { getConstraints, getExamples, getHealth, streamScenario } from './api.js'
import { Card, Term } from './components/Basics.jsx'
import { Brief, Market, Mitigations, RedFlags, Trace, Understood } from './components/Insights.jsx'
import { Covenants, ImpactChart, KpiTiles } from './components/Numbers.jsx'
import { BreakEven, MonthlyCash, Team } from './components/Team.jsx'
import Pipeline from './components/Pipeline.jsx'
import Progress from './components/Progress.jsx'
import QuestionBar from './components/QuestionBar.jsx'
import Rules from './components/Rules.jsx'
import { ThemeContext, useThemeState } from './theme.js'

// Each results section fades/slides in a little after the previous one.
const Reveal = ({ i, children }) => <div className="reveal" style={{ '--i': i }}>{children}</div>

function useTicker(running) {
  const [now, setNow] = useState(0)
  const t0 = useRef(0)
  useEffect(() => {
    if (!running) return
    t0.current = performance.now(); setNow(0)
    const id = setInterval(() => setNow((performance.now() - t0.current) / 1000), 100)
    return () => clearInterval(id)
  }, [running])
  return now
}

export default function App() {
  const theme = useThemeState()
  const [health, setHealth] = useState(null)
  const [examples, setExamples] = useState([])
  const [rules, setRules] = useState([])
  const [running, setRunning] = useState(false)
  const [done, setDone] = useState({})
  const [skipped, setSkipped] = useState({})
  const [elapsed, setElapsed] = useState(null)
  const [report, setReport] = useState(null)
  const [error, setError] = useState(null)
  const last = useRef({ question: '', overrides: {} })
  const ticker = useTicker(running)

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
    setRunning(true); setDone({}); setSkipped({}); setError(null); setElapsed(null)
    const t0 = performance.now()
    try {
      await streamScenario({ question, overrides, useSaved }, (ev) => {
        if (ev.type === 'step') {
          setDone((d) => ({ ...d, [ev.step]: ev.seconds ?? 0 }))
          if (ev.skipped) setSkipped((k) => ({ ...k, [ev.step]: true }))
        }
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
    : !ready ? 'AI offline'
    : warm === 'ready' ? 'AI ready · local'
    : warm?.startsWith('failed') ? 'AI warm-up failed'
    : 'Warming up AI…'
  const healthCls = ready && warm === 'ready' ? 'ok' : ready ? 'warming' : 'bad'
  const doneCount = Object.keys(done).length

  return (
    <ThemeContext.Provider value={theme}>
      <div className="backdrop" aria-hidden="true" />
      <main className="page">
        <header className="top">
          <div className="brand">
            <span className="logo" aria-hidden="true">◆</span>
            <div>
              <h1>What-If <span className="grad">Financial Simulator</span></h1>
              <p className="sub">Delta Nile Manufacturing (fictional) · stress test in plain English · runs fully on this laptop</p>
            </div>
          </div>
          <div className="top-right">
            <span className={`health ${healthCls}`}>
              <span className="pulse-dot" aria-hidden="true" />{healthText}{health?.offline_mode ? ' · offline mode' : ''}
            </span>
            <button className="theme-btn" onClick={theme.toggle}
                    aria-label={`Switch to ${theme.mode === 'dark' ? 'light' : 'dark'} mode`}>
              {theme.mode === 'dark' ? '☀ Light' : '☾ Dark'}
            </button>
          </div>
        </header>

        <div className="top-grid">
          <QuestionBar onRun={(q) => run(q)} running={running} examples={examples} />
          <Rules rules={rules} onChange={refresh} disabled={running} />
        </div>

        {(running || elapsed != null) && (
          <Card className="pipe-card" title="Live pipeline"
                subtitle="Question agent → calculator → team of specialist agents → brief"
                right={
                  <div className="pipe-right">
                    {running
                      ? <span className="timer live">● {ticker.toFixed(1)}s · {doneCount}/11 steps</span>
                      : <span className="timer">Total {elapsed.toFixed(1)}s</span>}
                    {report?.from_saved && !running &&
                      <span className="tag">⚡ saved result · {new Date(report.saved_at).toLocaleTimeString()}</span>}
                  </div>}>
            <div className="pipe-wide"><Pipeline done={done} skipped={skipped} active={running} /></div>
            <div className="pipe-narrow"><Progress done={done} skipped={skipped} active={running} elapsed={null} /></div>
            <div className="pipe-bar" aria-hidden="true"><span style={{ width: `${(doneCount / 11) * 100}%` }} /></div>
            {report?.from_saved && !running && (
              <button className="small-btn ghost" onClick={() => run(last.current.question, last.current.overrides, false)}>
                ↻ Run fresh with the live AI
              </button>
            )}
          </Card>
        )}

        {error && <div className="banner bad-banner">Something went wrong: {error}</div>}

        {report && (
          <div key={report.question + (report.saved_at || '') + JSON.stringify(report.assumptions)}
               className={`results ${running ? 'stale' : ''}`}>
            <div className="col-main">
              <Reveal i={0}><Brief report={report} /></Reveal>
              <Reveal i={1}><KpiTiles comparison={report.comparison} /></Reveal>
              <Reveal i={2}><Covenants covenants={report.covenants} comparison={report.comparison} stepUp={report.step_up_triggered} /></Reveal>
              <Reveal i={3}><Team team={report.team} /></Reveal>
              {report.monthly?.scenario?.length > 0 && <Reveal i={4}><MonthlyCash monthly={report.monthly} /></Reveal>}
              <Reveal i={5}><BreakEven items={report.breakevens || []} /></Reveal>
              <Reveal i={6}><ImpactChart comparison={report.comparison} /></Reveal>
              <Reveal i={7}><RedFlags flags={report.red_flags} /></Reveal>
              <Reveal i={8}><Mitigations items={report.mitigations} rules={report.constraints} /></Reveal>
            </div>
            <aside className="col-side">
              <Reveal i={1}>
                <Understood report={report} assumptions={report.assumptions} running={running}
                            onRerun={(ov) => run(last.current.question, { ...last.current.overrides, ...ov })} />
              </Reveal>
              <Reveal i={2}><Market market={report.market} /></Reveal>
              <Reveal i={3}><Trace trace={report.trace} /></Reveal>
            </aside>
          </div>
        )}

        {!report && !running && (
          <section className="intro">
            <div className="intro-steps">
              {[
                ['💬', 'Ask', 'Type any what-if in plain English, or pick an example.'],
                ['🧮', 'Calculate', 'Python computes every number, month by month. The AI never does math.'],
                ['👥', 'Specialists', 'Treasury, workforce, customer and contract agents each read their own data.'],
                ['✍️', 'Decide', 'A brief with cited contract clauses and options the calculator re-tests.'],
              ].map(([icon, t, d], i) => (
                <div key={t} className="intro-step reveal" style={{ '--i': i }}>
                  <span className="intro-icon" aria-hidden="true">{icon}</span>
                  <div className="strong">{i + 1}. {t}</div>
                  <p className="muted small">{d}</p>
                </div>
              ))}
            </div>
            <p className="muted small intro-foot">
              Every <Term name="Covenant">loan promise</Term> is checked against the contracts. Rules you add on the right are
              remembered and applied to every run.
            </p>
          </section>
        )}
      </main>
    </ThemeContext.Provider>
  )
}
