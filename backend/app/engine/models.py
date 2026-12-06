"""Data shapes for the calculator: the company, its contract terms, and a shock."""
import json
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app import config


# ---------- Company (data/company.json) ----------

class Market(BaseModel):
    usd_egp: float
    egp_policy_rate_pct: float
    usd_base_rate_pct: float


class Income(BaseModel):
    revenue: float
    usd_materials_usd_m: float
    local_materials: float
    factory_overheads: float
    wages: float
    other_opex: float
    depreciation: float
    capex: float
    tax_rate_pct: float


class Balance(BaseModel):
    cash: float
    dso_days: float


class UsdLoan(BaseModel):
    principal_usd_m: float
    margin_pct: float
    annual_repayment_usd_m: float


class EgpRevolver(BaseModel):
    limit: float
    drawn: float
    margin_pct: float
    annual_repayment: float


class Debt(BaseModel):
    usd_term_loan: UsdLoan
    egp_revolver: EgpRevolver


class Company(BaseModel):
    name: str
    market: Market
    income: Income
    balance: Balance
    debt: Debt


# ---------- Contract terms (data/contract_terms.json) ----------

class Source(BaseModel):
    doc: str
    clause: str
    quote: str


class FxSharing(BaseModel):
    threshold_pct: float
    supplier_share: float
    source: Source


class StepUp(BaseModel):
    leverage_above: float
    add_rate_pct: float
    source: Source


class PriceCap(BaseModel):
    max_increase_pct: float
    notice_days: int
    source: Source


class BoardApproval(BaseModel):
    above_pct: float
    source: Source


class Covenant(BaseModel):
    id: str
    name: str
    metric: str
    op: Literal[">=", "<="]
    threshold: float
    source: Source


class ContractTerms(BaseModel):
    supplier_fx_sharing: Optional[FxSharing] = None
    egp_margin_step_up: Optional[StepUp] = None
    customer_price_cap: Optional[PriceCap] = None
    board_price_approval: Optional[BoardApproval] = None
    covenants: list[Covenant] = []


# ---------- Shock: the knobs a scenario can turn ----------

class Shock(BaseModel):
    """Every field is optional. None means 'unchanged from baseline'."""
    usd_egp_rate: Optional[float] = Field(None, gt=0, description="New USD/EGP rate, e.g. 70")
    egp_rate_change_bps: Optional[float] = Field(None, description="Change in Egypt's central bank rate, in basis points (100 = 1%)")
    usd_rate_change_bps: Optional[float] = Field(None, description="Change in the USD base rate (SOFR), in basis points")
    volume_change_pct: Optional[float] = Field(None, gt=-100, description="Change in units sold, e.g. -20")
    price_change_pct: Optional[float] = Field(None, gt=-100, description="Change in our selling prices, e.g. 10")
    input_cost_change_pct: Optional[float] = Field(None, gt=-100, description="Change in raw material prices (in their own currency)")
    wage_change_pct: Optional[float] = Field(None, gt=-100, description="Change in salaries")
    dso_change_days: Optional[float] = Field(None, description="Customers pay this many days later (+) or earlier (-)")
    changes: list["ItemChange"] = Field(default_factory=list, description="Any other number in the books (see engine/items.py)")


class ItemChange(BaseModel):
    item: str
    mode: Literal["pct", "add", "set"]
    value: float


Shock.model_rebuild()


# ---------- Loaders ----------

def load_company(path: Path = config.DATA_DIR / "company.json") -> Company:
    return Company.model_validate(json.loads(path.read_text(encoding="utf-8")))


def load_terms(path: Path = config.DATA_DIR / "contract_terms.json") -> ContractTerms:
    return ContractTerms.model_validate(json.loads(path.read_text(encoding="utf-8")))
