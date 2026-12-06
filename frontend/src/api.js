// Talks to the FastAPI backend (proxied by Vite at /api).

export async function getHealth() {
  const r = await fetch('/api/health')
  if (!r.ok) throw new Error(`HTTP ${r.status}`)
  return r.json()
}

// Runs the full pipeline. Calls onEvent for every server-sent event:
// {type:'step', step, label, seconds} ... then {type:'report', report} or {type:'error', message}
export async function streamScenario({ question, constraints = [], overrides = {} }, onEvent) {
  const res = await fetch('/api/scenario/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, constraints, overrides }),
  })
  if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`)
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const parts = buffer.split('\n\n')
    buffer = parts.pop()
    for (const part of parts) {
      const line = part.trim()
      if (line.startsWith('data:')) onEvent(JSON.parse(line.slice(5)))
    }
  }
}
