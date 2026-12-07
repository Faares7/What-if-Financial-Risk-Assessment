import { useState } from 'react'
import { ratio, money } from '../format.js'
import { Card, Citation, Collapsible, Severity, Status, Term } from './Basics.jsx'

export function Brief({ report }) {
  const c = report.risk_checks || {}
  const total = report.covenants?.length || 0
  const broken = (report.covenants || []).filter((x) => !x.ok).length
  const level = broken === 0 ? 'safe' : broken === total ? 'critical' : 'serious'
  return (
    <Card className={`brief verdict-${level}`}>
      <div className="verdict">
        <span className="verdict-icon" aria-hidden="true">{broken === 0 ? '✓' : '✕'}</span>
        <div>
          <div className="verdict-big">
            {broken === 0 ? `All ${total} loan promises kept` : `${broken} of ${total} loan promises broken`}
          </div>
          <div className="verdict-q">“{report.question}”</div>
        </div>
      </div>
      <p className="headline">{report.headline}</p>
      <p>{report.brief}</p>
      <div className="trust">
        {report.number_check?.ok
          ? <span className="status good">✓ Every number checked against the calculator</span>
          : <span className="status bad">✕ Unverified numbers: {report.number_check?.unknown_numbers?.join(', ')}</span>}
        <span className="muted small">
          Citations checked · {c.quotes_replaced || 0} quote(s) corrected · {(c.dropped_contradicting_calculator || 0) + (c.dropped_invalid_clause || 0)} claim(s) removed
          {report.number_check?.sentences_removed > 0 &&
            <span title={report.number_check.removed.join('\n')}> · {report.number_check.sentences_removed} AI sentence(s) removed: made-up number or contradicted the calculator</span>}
        </span>
      </div>
      {report.confidence && (
        <div className="trust">
          <span className={`confidence ${report.confidence.level}`}>
            Confidence: {report.confidence.level === 'high' ? 'High' : report.confidence.level === 'medium' ? 'Medium' : 'Low'}
          </span>
          <span className="muted small">{report.confidence.reasons.join(' · ')}</span>
        </div>
      )}
    </Card>
  )
}

export function RedFlags({ flags }) {
  return (
    <Card title="Red flags from the contracts" subtitle="Each warning cites the exact clause it comes from">
      {flags.length === 0 && <p className="muted">No contract risks found for this scenario.</p>}
      <ul className="flags">
        {flags.map((f, i) => (
          <li key={i} className={`flag flag-${f.severity}`}>
            <div className="flag-head">
              <Severity level={f.severity} />
              <span className="strong">{f.title}</span>
              {f.source === 'calculator' && <span className="tag">from calculator</span>}
            </div>
            <p>{f.explanation}</p>
            <blockquote>“{f.quote}”</blockquote>
            <div className="flag-foot">
              <Citation doc={f.doc} clause={f.clause} page={f.page} />
              {f.quote_replaced && <span className="tag" title="The AI's quote did not match the contract, so the real clause text is shown">quote corrected</span>}
            </div>
          </li>
        ))}
      </ul>
    </Card>
  )
}

export function Mitigations({ items, rules = [] }) {
  return (
    <Card title="Options" subtitle="Proposed by the AI, then re-tested by the calculator">
      {rules.length > 0 && (
        <p className="small muted rules-applied">
          Applying {rules.length} CFO rule{rules.length > 1 ? 's' : ''}: {rules.map((r) => `“${r.text}”`).join(' · ')}
        </p>
      )}
      <div className="options">
        {items.map((m, i) => {
          const r = m.result
          const lv = m.levers_applied || {}
          const signed = (v) => `${v > 0 ? '+' : ''}${v}%`
          const levers = [
            lv.price_change_pct && `Prices ${signed(lv.price_change_pct)}`,
            lv.extra_credit_line && `New credit line ${money(lv.extra_credit_line)}`,
            lv.input_cost_change_pct && `Materials ${signed(lv.input_cost_change_pct)}`,
            lv.wage_change_pct && `All salaries ${signed(lv.wage_change_pct)}`,
            lv.capex_change_pct && `Investment spending ${signed(lv.capex_change_pct)}`,
            lv.overheads_change_pct && `Factory overheads ${signed(lv.overheads_change_pct)}`,
          ].filter(Boolean)
          const broken = r ? r.covenants.filter((c) => !c.ok).map((c) => c.name) : []
          return (
            <div className="option" key={i}>
              <div className="strong">{m.title}</div>
              <p className="small">{m.description}</p>
              {levers.length > 0 && <div className="chips">{levers.map((l) => <span key={l} className="chip static">{l}</span>)}</div>}
              {r ? (
                <div className="option-result">
                  <div><Term name="DSCR">Coverage</Term>: <b>{ratio(r.dscr)}</b> · <Term name="Leverage">Debt-to-profit</Term>: <b>{ratio(r.leverage)}</b></div>
                  {r.fixes_all_breaches
                    ? <Status ok okText="Fixes all broken promises" />
                    : <Status ok={false} badText={`Still broken: ${broken.join(', ')}`} />}
                </div>
              ) : (
                <div className="option-result muted small">Negotiation step: no numbers to test.</div>
              )}
              {m.notes?.length > 0 && <ul className="notes">{m.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
            </div>
          )
        })}
      </div>
    </Card>
  )
}

export function Understood({ report, assumptions, onRerun, running }) {
  const elasticity = assumptions.find((a) => a.id === 'price_elasticity')
  const [value, setValue] = useState(elasticity?.value ?? -0.5)
  const applied = report.contract_context.filter((c) => c.applies)
  return (
    <Card title="I understood" subtitle={`“${report.question}”`}>
      {report.understood.length > 0
        ? <ul className="understood">{report.understood.map((u) => <li key={u}>{u}</li>)}</ul>
        : <p className="muted">No number could be changed for this question.</p>}
      {report.chain?.length > 0 && (
        <div className="sub-block">
          <div className="mini-title"><Term name="Knock-on">Knock-on effects (calculated)</Term></div>
          <ul className="chain">{report.chain.map((c) => <li key={c}>{c}</li>)}</ul>
        </div>
      )}
      {report.estimates?.length > 0 && (
        <div className="banner warn">
          <div className="strong">Estimated by the AI</div>
          <div className="small">Your question gave no numbers for: {report.estimated_for.join('; ')}. The AI chose these
            moderate moves (capped by the software). Ask again with your own numbers to replace them.</div>
          <ul className="notes">{report.estimates.map((e) => <li key={e}>{e}</li>)}</ul>
        </div>
      )}
      {report.parser_assumptions.length > 0 && (
        <div className="sub-block"><div className="mini-title">How it was read</div>
          <ul className="notes">{report.parser_assumptions.map((a) => <li key={a}>{a}</li>)}</ul></div>
      )}
      {report.ignored.length > 0 && (
        <div className="sub-block"><div className="mini-title">Ignored (not in the question)</div>
          <ul className="notes">{report.ignored.map((a) => <li key={a}>{a}</li>)}</ul></div>
      )}
      {report.unsupported.length > 0 && (
        <div className="banner info">Not calculated: {report.unsupported.join('; ')}. Answered from the contracts only.</div>
      )}

      <div className="sub-block">
        <div className="mini-title">Assumptions used</div>
        <table className="table compact">
          <tbody>
            {applied.map((c) => (
              <tr key={c.id}><td colSpan={2}>{c.effect}<br /><Citation doc={c.source.doc} clause={c.source.clause} /></td></tr>
            ))}
            {assumptions.map((a) => (
              <tr key={a.id}>
                <td>
                  {a.id === 'price_elasticity' ? <Term name="Elasticity">{a.label}</Term> : a.label}
                  <div className="muted small">{a.source}</div>
                </td>
                <td className="right">
                  {a.editable ? (
                    <input type="number" step="0.1" className="num-input" value={value}
                           onChange={(e) => setValue(e.target.value)} disabled={running} />
                  ) : a.value}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {elasticity && Number(value) !== elasticity.value && (
          <button className="small-btn" disabled={running} onClick={() => onRerun({ price_elasticity: Number(value) })}>
            Re-run with elasticity {value}
          </button>
        )}
      </div>
    </Card>
  )
}

export function Market({ market }) {
  const fx = market.fx
  return (
    <Card title="Market context" subtitle="External Market agent: looks only at what this question changes">
      {market.topics?.length > 0 && (
        <div className="agents-off">
          {market.topics.map((t) => <span key={t} className="agent-chip">{t}</span>)}
        </div>
      )}
      <div className="fx">
        <div>
          <div className="muted small"><Term name="USD/EGP" /> today</div>
          <div className="fx-value">{fx.usd_egp.toFixed(2)}</div>
        </div>
        <span className={`tag ${fx.live ? 'live' : ''}`}>{fx.live ? '● live' : 'saved snapshot'}</span>
      </div>
      <div className="muted small">{fx.source} · {new Date(fx.as_of).toLocaleString()}</div>
      <ul className="notes market-notes">{market.notes.map((n) => <li key={n}>{n}</li>)}</ul>
      {market.auto && <div className="muted small">Written by the software: the AI's notes did not pass the checks</div>}
      {market.notes_dropped > 0 && (
        <div className="muted small" title={(market.removed || []).map((x) => `${x.why}: ${x.text}`).join('\n\n')}>
          {market.notes_dropped} AI note(s) removed by the checks (hover to see why).
        </div>
      )}
    </Card>
  )
}

export function Trace({ trace }) {
  return (
    <Card>
      <Collapsible title="Show the math (every number in the scenario and its formula)">
        <table className="table compact trace">
          <tbody>
            {trace.map((t) => (
              <tr key={t.key}>
                <td>{t.label}</td>
                <td className="right strong">{t.value == null ? 'n/a' : t.value.toLocaleString('en-US', { maximumFractionDigits: 3 })}</td>
                <td className="muted small">{t.formula}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Collapsible>
    </Card>
  )
}
