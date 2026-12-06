import { useState } from 'react'
import { GLOSSARY } from '../format.js'

// A finance word with a plain-English ⓘ tooltip (hover or keyboard focus).
export function Term({ name, children }) {
  const text = GLOSSARY[name]
  if (!text) return children ?? name
  return (
    <span className="term" tabIndex={0}>
      {children ?? name}
      <span className="term-i" aria-hidden="true">ⓘ</span>
      <span className="term-tip" role="tooltip">{text}</span>
    </span>
  )
}

export function Card({ title, subtitle, children, className = '', right }) {
  return (
    <section className={`card ${className}`}>
      {(title || right) && (
        <div className="card-head">
          <div>
            {title && <h2>{title}</h2>}
            {subtitle && <p className="muted small">{subtitle}</p>}
          </div>
          {right}
        </div>
      )}
      {children}
    </section>
  )
}

// Status always = icon + word, never color alone.
export function Status({ ok, okText = 'OK', badText = 'BROKEN' }) {
  return ok
    ? <span className="status good">✓ {okText}</span>
    : <span className="status bad">✕ {badText}</span>
}

export function Severity({ level }) {
  const icon = { high: '▲', medium: '◆', low: '●' }[level] || '●'
  return <span className={`sev sev-${level}`}>{icon} {level}</span>
}

export function Citation({ doc, clause, page }) {
  return (
    <span className="cite">
      📄 {doc} · Clause {clause}{page ? ` · page ${page}` : ''}
    </span>
  )
}

export function Collapsible({ title, children, defaultOpen = false }) {
  const [open, setOpen] = useState(defaultOpen)
  return (
    <div className="collapsible">
      <button className="link-btn" onClick={() => setOpen(!open)} aria-expanded={open}>
        {open ? '▾' : '▸'} {title}
      </button>
      {open && <div className="collapsible-body">{children}</div>}
    </div>
  )
}
