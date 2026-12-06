// Talks to the FastAPI backend (proxied by Vite at /api).

async function json(url, opts) {
  const r = await fetch(url, opts)
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `HTTP ${r.status}`)
  return r.json()
}

export const getHealth = () => json('/api/health')
export const getExamples = () => json('/api/examples')
export const getConstraints = () => json('/api/constraints')
export const addConstraint = (text) =>
  json('/api/constraints', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) })
export const deleteConstraint = (id) => json(`/api/constraints/${id}`, { method: 'DELETE' })

// Runs the full pipeline. Calls onEvent for every server-sent event:
// {type:'step', step, label, seconds} ... then {type:'report', report} or {type:'error', message}
export async function streamScenario({ question, overrides = {}, useSaved = true }, onEvent) {
  const res = await fetch('/api/scenario/stream', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, overrides, use_saved: useSaved }),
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
