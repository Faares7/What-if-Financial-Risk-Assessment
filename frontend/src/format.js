// Number formatting and the plain-English glossary used by the ⓘ tooltips.

export const money = (v) => (v == null ? 'n/a' : `EGP ${v.toLocaleString('en-US', { maximumFractionDigits: 1, minimumFractionDigits: 1 })}M`)
export const ratio = (v) => (v == null ? 'n/a' : `${v.toFixed(2)}x`)
export const pct = (v) => (v == null ? 'n/a' : `${v.toFixed(1)}%`)
export const months = (v) => (v == null ? 'No cash burn' : `${v.toFixed(1)} months`)

// How to show each KPI, and whether a higher value is good.
export const KPI = {
  revenue: { fmt: money, up: true },
  gross_margin_pct: { fmt: pct, up: true },
  ebitda: { fmt: money, up: true, term: 'EBITDA' },
  interest: { fmt: money, up: false },
  net_income: { fmt: money, up: true },
  dscr: { fmt: ratio, up: true, term: 'DSCR' },
  leverage: { fmt: ratio, up: false, term: 'Leverage' },
  free_cash_flow: { fmt: money, up: true, term: 'Free cash flow' },
  cash_end: { fmt: money, up: true },
  cash_low: { fmt: money, up: true },
  liquidity: { fmt: money, up: true, term: 'Liquidity' },
  runway_months: { fmt: months, up: true, term: 'Runway' },
}

export const fmtKpi = (key, v) => (KPI[key]?.fmt || ((x) => x))(v)

export const GLOSSARY = {
  'USD/EGP': 'How many Egyptian pounds one US dollar costs. 50 means $1 = EGP 50. Higher = the pound is weaker.',
  EBITDA: 'Operating profit: money made from normal business before paying loan interest and taxes. It is the money available to pay the banks.',
  DSCR: 'Loan payment coverage = operating profit / yearly loan payments. 1.47x means EGP 1.47 earned for every EGP 1 owed this year. The bank requires at least 1.25x.',
  Leverage: 'Net debt / EBITDA: roughly how many years of operating profit it would take to repay all debt (after using the cash we have). The bank allows at most 3.0x.',
  Covenant: 'A promise written into a loan contract to keep certain numbers healthy. Breaking one lets the bank demand early repayment, raise the interest or add penalties.',
  'Step-up': 'An automatic penalty clause: if debt gets too high, the interest rate on the EGP loan goes up by 1%.',
  'Cross-default': 'A domino clause: breaking a promise to one bank automatically counts as a default with the other bank too.',
  Waiver: 'Formally asking the bank to excuse a broken promise for this period, usually for a fee and a recovery plan.',
  Elasticity: 'How much customers react to a price rise. -0.5 means a 10% price rise loses about 5% of units sold.',
  Liquidity: 'Cash in the bank plus credit lines we can still draw.',
  Runway: 'How many months the cash and unused credit would last at the current rate of cash burn.',
  'Free cash flow': 'Cash left at the end of the year after paying costs, taxes, investments and all loan payments.',
  'Break-even': 'The point where things tip over: how far a number (like the dollar rate) can move before a loan promise breaks.',
  'Knock-on': 'A chain reaction the calculator applies automatically, e.g. a dearer dollar pushes up inflation, which pushes up the union pay raise.',
  Severance: 'One-off payment to employees who are let go, set by labour law and the company HR policy.',
  'Basis points': 'Bankers’ unit for interest rates: 100 basis points = 1%.',
}
