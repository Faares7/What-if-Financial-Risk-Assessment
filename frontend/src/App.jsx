import { useEffect, useState } from 'react'

// Phase 1: a system-status screen. The dashboard is built on top of this in Phase 5.
export default function App() {
  const [health, setHealth] = useState(null)
  const [error, setError] = useState(null)

  const load = () => {
    setError(null)
    fetch('/api/health')
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then(setHealth)
      .catch((e) => setError(e.message))
  }

  useEffect(load, [])

  return (
    <main className="page">
      <header>
        <h1>What-If Financial Simulator</h1>
        <p className="sub">Delta Nile Manufacturing (fictional) · stress-testing dashboard</p>
      </header>

      <section className="card">
        <div className="card-head">
          <h2>System status</h2>
          <button onClick={load}>Refresh</button>
        </div>
        {error && <p className="bad">Backend not reachable: {error}</p>}
        {!health && !error && <p>Checking…</p>}
        {health && (
          <ul className="status">
            <Row label="Backend API" ok={health.backend === 'ok'} />
            <Row label="Ollama (local AI)" ok={health.ollama} />
            {Object.entries(health.models).map(([name, ok]) => (
              <Row key={name} label={`Model: ${name}`} ok={ok} />
            ))}
            <li>
              <span>Mode</span>
              <span>{health.offline_mode ? 'Offline (saved market data)' : 'Online (live market data)'}</span>
            </li>
          </ul>
        )}
      </section>
    </main>
  )
}

function Row({ label, ok }) {
  return (
    <li>
      <span>{label}</span>
      <span className={ok ? 'good' : 'bad'}>{ok ? '● ready' : '● missing'}</span>
    </li>
  )
}
